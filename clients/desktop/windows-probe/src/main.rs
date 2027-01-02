#[path = "../../src-tauri/src/mpv.rs"]
mod mpv;

use anyhow::{Result, bail, ensure};
use serde_json::{Value, json};
use std::{
    fs,
    path::Path,
    sync::{
        Arc,
        atomic::{AtomicBool, AtomicU32, Ordering::Relaxed},
    },
    thread,
    time::{Duration, Instant},
};
use windows::{
    Foundation::{TypedEventHandler, Uri},
    Media::{
        Core::MediaSource,
        Playback::{MediaPlayer, MediaPlayerFailedEventArgs},
    },
    Win32::System::WinRT::{RO_INIT_MULTITHREADED, RoInitialize},
    core::{HSTRING, IInspectable},
};

fn native(path: &Path, seconds: f64) -> Result<Value> {
    let player = MediaPlayer::new()?;
    let result = (|| -> Result<Value> {
        player.SetIsMuted(true)?;
        player.SetIsVideoFrameServerEnabled(true)?;
        let frames = Arc::new(AtomicU32::new(0));
        let counter = frames.clone();
        player.VideoFrameAvailable(&TypedEventHandler::<MediaPlayer, IInspectable>::new(
            move |_, _| {
                counter.fetch_add(1, Relaxed);
                Ok(())
            },
        ))?;
        let failed = Arc::new(AtomicBool::new(false));
        let flag = failed.clone();
        player.MediaFailed(
            &TypedEventHandler::<MediaPlayer, MediaPlayerFailedEventArgs>::new(move |_, args| {
                if let Some(args) = args.as_ref() {
                    eprintln!(
                        "MediaFailed {:?} {:?}",
                        args.ExtendedErrorCode(),
                        args.ErrorMessage()
                    );
                }
                flag.store(true, Relaxed);
                Ok(())
            }),
        )?;
        let uri = tauri::Url::from_file_path(path).map_err(|_| anyhow::anyhow!("path"))?;
        let source = MediaSource::CreateFromUri(&Uri::CreateUri(&HSTRING::from(uri.as_str()))?)?;
        let session = player.PlaybackSession()?;
        player.SetSource(&source)?;
        player.Play()?;
        let start = Instant::now();
        loop {
            ensure!(!failed.load(Relaxed), "MediaFailed");
            let pos = session.Position()?.Duration as f64 / 1e7;
            let n = frames.load(Relaxed);
            if pos >= seconds && n >= 12 {
                return Ok(
                    json!({"frames":n,"position":pos,"width":session.NaturalVideoWidth()?,"elapsed":start.elapsed().as_secs_f64()}),
                );
            }
            ensure!(
                start.elapsed().as_secs_f64() < seconds + 6.,
                "timeout after {n} frames at {pos}"
            );
            thread::sleep(Duration::from_millis(50));
        }
    })();
    let _ = player.Close();
    result
}

fn libmpv(path: &Path, seconds: f64, null: bool) -> Result<Value> {
    let p = mpv::Player::new(true, false, false)?;
    static INVENTORY: std::sync::Once = std::sync::Once::new();
    INVENTORY.call_once(|| eprintln!("libmpv decoders {}", p.codecs()));
    if null {
        p.send(&["set", "vo", "null"])?;
        p.send(&["set", "hwdec", "no"])?;
    } else {
        p.send(&["set", "gpu-sw", "yes"])?;
    }
    let start = Instant::now();
    p.send(&["loadfile", path.to_str().unwrap()])?;
    loop {
        match p.poll(0.5) {
            mpv::Status::Done | mpv::Status::Eof | mpv::Status::Failed => bail!("playback stopped"),
            _ => {}
        }
        let pos = p.get("time-pos").parse::<f64>().unwrap_or_default();
        if pos >= seconds {
            ensure!(!p.get("video-out-params/w").is_empty(), "no decoded video");
            ensure!(
                !p.get("audio-params/samplerate").is_empty(),
                "no decoded audio"
            );
            let mut stats = json!({"position":pos,"elapsed":start.elapsed().as_secs_f64()});
            for key in [
                "current-vo",
                "video-out-params/w",
                "audio-codec-name",
                "audio-params/samplerate",
                "hwdec-current",
                "video-params/gamma",
                "video-target-params/gamma",
                "frame-drop-count",
                "decoder-frame-drop-count",
                "gpu-context",
                "vo-passes/count",
            ] {
                stats[key] = json!(p.get(key));
            }
            return Ok(stats);
        }
        ensure!(start.elapsed().as_secs_f64() < seconds + 6., "timeout");
    }
}

fn run(engine: &str) -> Result<()> {
    if engine == "windows" {
        // Dedicated MTA for WinRT. This thread exits after the probe.
        unsafe { RoInitialize(RO_INIT_MULTITHREADED)? };
    }
    let mut files = fs::read_dir("signals")?.collect::<std::io::Result<Vec<_>>>()?;
    files.sort_by_key(|e| e.file_name());
    for f in files {
        let name = f.file_name().to_string_lossy().to_string();
        if !matches!(
            f.path().extension().and_then(|v| v.to_str()),
            Some("mp4" | "mkv" | "webm")
        ) {
            continue;
        }
        let path = std::env::current_dir()?.join(f.path());
        let seconds = if matches!(name.as_str(), "baseline.mp4" | "hdr10.mkv") {
            7.
        } else {
            1.5
        };
        fs::write("phase", &name)?;
        let result = match engine {
            "windows" => native(&path, seconds),
            "mpv" | "software" => libmpv(&path, seconds, engine == "software"),
            _ => bail!("engine"),
        };
        let row = match result {
            Ok(v) => json!({"file":name,"ok":true,"stats":v}),
            Err(e) => json!({"file":name,"ok":false,"error":e.to_string()}),
        };
        println!("{row}");
        fs::write("phase", "transition")?;
    }
    Ok(())
}

#[tauri::command]
fn mounted(app: tauri::AppHandle) {
    static STARTED: AtomicBool = AtomicBool::new(false);
    if STARTED.swap(true, Relaxed) {
        return;
    }
    thread::spawn(move || {
        fs::write("phase", "idle").unwrap();
        thread::sleep(Duration::from_secs(5));
        let result = run(&std::env::args().nth(1).unwrap());
        if let Err(e) = &result {
            eprintln!("{e:?}");
        }
        app.exit(i32::from(result.is_err()));
    });
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![mounted])
        .setup(|app| {
            tauri::WebviewWindowBuilder::new(
                app,
                "main",
                tauri::WebviewUrl::App("index.html".into()),
            )
            .title("Ferelix")
            .inner_size(1216., 800.)
            .initialization_script(include_str!("mount.js"))
            .build()?;
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("Tauri");
}
