// Isolate the system decoder check from presentation, sound devices and WebView2.
use anyhow::{Result, bail};
use serde_json::{Value, json};
use std::{
    process::{Command, Stdio},
    time::{Duration, Instant},
};
use windows::{
    Win32::{
        Media::MediaFoundation::*,
        System::WinRT::{RO_INIT_MULTITHREADED, RoInitialize},
    },
    core::HSTRING,
};
fn sample(path: &HSTRING, audio: bool) -> Result<u32> {
    let (stream, kind, formats) = if audio {
        (
            MF_SOURCE_READER_FIRST_AUDIO_STREAM.0 as u32,
            MFMediaType_Audio,
            vec![MFAudioFormat_PCM, MFAudioFormat_Float],
        )
    } else {
        (
            MF_SOURCE_READER_FIRST_VIDEO_STREAM.0 as u32,
            MFMediaType_Video,
            vec![
                MFVideoFormat_NV12,
                MFVideoFormat_P010,
                MFVideoFormat_YV12,
                MFVideoFormat_I420,
            ],
        )
    };
    // SAFETY: MF startup and MTA initialization precede all reads. All output
    // pointers refer to scoped values and COM wrappers release the samples.
    unsafe {
        let reader = MFCreateSourceReaderFromURL(path, None)?;
        for format in formats {
            let ty = MFCreateMediaType()?;
            ty.SetGUID(&MF_MT_MAJOR_TYPE, &kind)?;
            ty.SetGUID(&MF_MT_SUBTYPE, &format)?;
            if reader.SetCurrentMediaType(stream, None, &ty).is_err() {
                continue;
            }
            for _ in 0..20 {
                let mut flags = 0;
                let mut buffer = None;
                reader.ReadSample(stream, 0, None, Some(&mut flags), None, Some(&mut buffer))?;
                if let Some(b) = buffer {
                    let n = b.GetTotalLength()?;
                    if n > 0 {
                        return Ok(n);
                    }
                }
                if flags & 3 != 0 {
                    break;
                }
            }
        }
    }
    bail!("no decoded sample")
}

// A synchronous reader can stall on a single stream. Give each stream its
// own MF lifetime and preserve the other measurements on timeout.
fn isolated(name: &str, key: &str) -> Result<Value> {
    let mut child = Command::new(std::env::current_exe()?)
        .args(["track", name, key])
        .stdout(Stdio::piped())
        .spawn()?;
    let start = Instant::now();
    loop {
        if let Some(status) = child.try_wait()? {
            anyhow::ensure!(status.success(), "sample worker failed: {status}");
            return Ok(serde_json::from_slice(&child.wait_with_output()?.stdout)?);
        }
        if start.elapsed() > Duration::from_secs(5) {
            child.kill()?;
            child.wait()?;
            return Ok(json!("timeout"));
        }
        std::thread::sleep(Duration::from_millis(25));
    }
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    if args.get(1).is_some_and(|s| s == "track") {
        let path = std::env::current_dir()?.join("signals").join(&args[2]);
        // SAFETY: this worker owns the MTA and shuts down MF after sample drops its reader.
        unsafe {
            RoInitialize(RO_INIT_MULTITHREADED)?;
            MFStartup(MF_VERSION, MFSTARTUP_FULL)?;
        }
        let result = match sample(&HSTRING::from(path.as_os_str()), args[3] == "audio") {
            Ok(n) => json!(n),
            Err(e) => json!(e.to_string()),
        };
        println!("{result}");
        unsafe {
            MFShutdown()?;
        }
        return Ok(());
    }
    for entry in std::fs::read_dir("signals")? {
        let entry = entry?;
        let name = entry.file_name().to_string_lossy().to_string();
        if name == "SHA256SUMS" {
            continue;
        }
        let mut row = json!({"file":name});
        for key in ["audio", "video"] {
            row[key] = isolated(&name, key)?;
        }
        println!("{row}");
    }
    Ok(())
}
