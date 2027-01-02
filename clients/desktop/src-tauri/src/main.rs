#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

mod mpv;
mod player;
mod server;
#[cfg(any(windows, test))]
mod update;
use player::{Action, Source};
use serde_json::{Value, json};
use server::Server;
use std::{
    fs,
    path::PathBuf,
    sync::{Mutex, mpsc::Sender},
};
use tauri::{AppHandle, Manager, State, WebviewWindow, Window, WindowEvent};

struct Playback {
    send: Sender<Action>,
    active: Mutex<Option<String>>,
    wid: Option<u64>,
    capabilities: Vec<String>,
}
fn capabilities() -> Vec<String> {
    mpv::Player::new(false, false, false)
        .map(|p| {
            p.codecs()
                .split(',')
                .filter(|s| !s.is_empty())
                .map(String::from)
                .collect()
        })
        .unwrap_or_default()
}
#[tauri::command]
fn info(server: State<Server>, playback: State<Playback>) -> Value {
    json!({"capabilities":playback.capabilities,"platform":if cfg!(windows){"win32"}else{"linux"},"server":server.current()})
}
#[tauri::command]
async fn discover(broadcast: Vec<u8>, dns: Vec<u8>) -> Vec<Value> {
    tauri::async_runtime::spawn_blocking(move || server::scan(broadcast, dns).unwrap_or_default())
        .await
        .unwrap_or_default()
}
#[tauri::command]
async fn connect(app: AppHandle, server: State<'_, Server>, base: String) -> Result<(), ()> {
    server.change(&base).await.map_err(|_| ())?;
    if base.is_empty() {
        let _ = app.clone().run_on_main_thread(move || stop(&app, None));
    }
    Ok(())
}

#[cfg(windows)]
fn native_id(video: &Window) -> Option<u64> {
    video.hwnd().ok().map(|h| h.0 as u64)
}
#[cfg(target_os = "linux")]
fn native_id(video: &Window) -> Option<u64> {
    use gtk::prelude::*;
    let w = video.gtk_window().ok()?;
    w.realize();
    w.window()?
        .downcast::<gdkx11::X11Window>()
        .ok()
        .map(|x| x.xid())
}

#[cfg(windows)]
fn owner(win: &WebviewWindow, video: &Window, active: bool) {
    #[link(name = "user32")]
    unsafe extern "system" {
        fn SetWindowLongPtrW(hwnd: isize, index: i32, value: isize) -> isize;
    }
    if let (Ok(w), Ok(v)) = (win.hwnd(), video.hwnd()) {
        // Both HWNDs belong to this UI thread. GWLP_HWNDPARENT sets the owner
        // of a top-level window so its controls stay above the video.
        unsafe {
            SetWindowLongPtrW(w.0 as isize, -8, if active { v.0 as isize } else { 0 });
        }
    }
}
#[cfg(target_os = "linux")]
fn owner(win: &WebviewWindow, video: &Window, active: bool) {
    use gtk::prelude::*;
    if let (Ok(w), Ok(v)) = (win.gtk_window(), video.gtk_window()) {
        w.set_transient_for(active.then_some(&v));
    }
}
fn sync(win: &WebviewWindow, video: &Window) {
    if win.is_minimized().unwrap_or(false) {
        let _ = video.hide();
    } else if let (Ok(pos), Ok(size)) = (win.inner_position(), win.inner_size()) {
        let _ = video.set_size(size);
        let _ = video.set_position(pos);
        if !video.is_visible().unwrap_or(false) {
            let _ = video.show();
            let _ = win.set_focus();
        }
    }
}
fn stop(app: &AppHandle, id: Option<&str>) {
    let Some(state) = app.try_state::<Playback>() else {
        return;
    };
    {
        let mut active = state.active.lock().unwrap();
        if active.is_none() || (id.is_some() && active.as_deref() != id) {
            return;
        }
        *active = None;
    }
    let _ = state.send.send(Action::Stop);
    if let (Some(win), Some(video)) = (app.get_webview_window("main"), app.get_window("video")) {
        owner(&win, &video, false);
        let _ = video.hide();
    }
}
#[tauri::command]
fn play(
    app: AppHandle,
    window: WebviewWindow,
    state: State<Playback>,
    server: State<Server>,
    mut source: Source,
) -> Result<(), ()> {
    source.url = server.stream(&source.url).map_err(|_| ())?;
    stop(&app, None);
    *state.active.lock().unwrap() = Some(source.id.clone());
    if let Some(video) = app.get_window("video") {
        owner(&window, &video, true);
        sync(&window, &video);
    }
    state
        .send
        .send(Action::Start(source, state.wid))
        .map_err(|_| ())
}
#[tauri::command]
fn control(
    app: AppHandle,
    state: State<Playback>,
    id: String,
    key: String,
    value: Option<Value>,
) -> bool {
    if key == "stop" {
        stop(&app, Some(&id));
        return true;
    }
    if state.active.lock().unwrap().as_ref() != Some(&id) {
        return false;
    }
    state
        .send
        .send(Action::Control(id, key, value.unwrap_or_default()))
        .is_ok()
}
#[cfg(target_os = "linux")]
fn init_locale() {
    // GTK normally calls setlocale(LC_ALL, "") during init. Do it once here
    // instead so libmpv always gets a decimal point, even with LC_ALL set.
    gtk::disable_setlocale();
    // SAFETY: main is still single-threaded, before GTK or Tauri starts workers.
    // The strings are static and we never retain the returned locale pointers.
    unsafe {
        libc::setlocale(libc::LC_ALL, c"".as_ptr());
        libc::setlocale(libc::LC_NUMERIC, c"C".as_ptr());
    }
}

fn main() {
    #[cfg(target_os = "linux")]
    init_locale();

    if std::env::args().nth(1).as_deref() == Some("--check-player") {
        // Exercise the same GTK initialization as Tauri when a display is available.
        #[cfg(target_os = "linux")]
        if std::env::var_os("DISPLAY").is_some() || std::env::var_os("WAYLAND_DISPLAY").is_some() {
            gtk::init().expect("GTK initialization");
        }
        std::process::exit(if capabilities().iter().any(|c| c == "hevc") {
            0
        } else {
            1
        });
    }
    let app = tauri::Builder::default()
        .register_asynchronous_uri_scheme_protocol("tauri", |ctx, req, responder| {
            let app = ctx.app_handle().clone();
            tauri::async_runtime::spawn(async move {
                let response = app.state::<Server>().serve(req).await.unwrap_or_else(|_| {
                    tauri::http::Response::builder()
                        .status(502)
                        .body(Vec::new())
                        .unwrap()
                });
                responder.respond(response);
            });
        })
        .invoke_handler(tauri::generate_handler![
            info, connect, discover, play, control
        ])
        .setup(|app| {
            let root = std::env::current_exe()?.parent().unwrap().to_owned();
            let ui = if cfg!(debug_assertions) || cfg!(feature = "visual") {
                PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../ui")
            } else {
                root.join("ui")
            };
            #[cfg(not(feature = "visual"))]
            let profile = app.path().app_local_data_dir()?;
            #[cfg(feature = "visual")]
            let profile = PathBuf::from(std::env::var("FERELIX_PROFILE")?);
            fs::create_dir_all(&profile)?;
            #[cfg(all(windows, not(feature = "visual")))]
            if root.join("updates.der").exists() {
                let handle = app.handle().clone();
                let destination = profile.clone();
                tauri::async_runtime::spawn(async move {
                    if let Ok(Some(pending)) = update::check(&root, &destination).await {
                        handle.manage(Mutex::new(Some(pending)));
                    }
                });
            }
            app.manage(Server::new(profile.join("server.txt"), ui)?);
            let video = tauri::WindowBuilder::new(app, "video")
                .title("Ferelix")
                .visible(false)
                .skip_taskbar(true)
                .decorations(false)
                .focused(false)
                .focusable(false)
                .build()?;
            let wid = native_id(&video);
            if wid.is_none() {
                video.destroy()?;
            } else {
                let _ = video.set_ignore_cursor_events(true);
            }
            let inventory = capabilities();
            #[cfg(feature = "visual")]
            eprintln!(
                "Loaded {} native decoders. Starting WebView",
                inventory.len()
            );
            let win = tauri::WebviewWindowBuilder::new(
                app,
                "main",
                tauri::WebviewUrl::App("index.html".into()),
            );
            #[cfg(all(windows, feature = "visual"))]
            let win = win.additional_browser_args(&format!(
                "--remote-debugging-port={} --lang=en-US --force-device-scale-factor=1",
                std::env::var("FERELIX_DEBUG_PORT")?.parse::<u16>()?
            ));
            let win = win
                .title("Ferelix")
                .inner_size(1280., 800.)
                .transparent(wid.is_some())
                .data_directory(profile.join("browser"))
                .initialization_script(include_str!("bridge.js"))
                .on_navigation(server::local)
                .on_new_window(|url, _| {
                    if server::external(&url) {
                        let _ = open::that_detached(url.as_str());
                    }
                    tauri::webview::NewWindowResponse::Deny
                })
                .on_page_load(|w, event| {
                    if matches!(event.event(), tauri::webview::PageLoadEvent::Started) {
                        stop(w.app_handle(), None)
                    }
                })
                .build()?;
            #[cfg(feature = "visual")]
            eprintln!("Initialized WebView");
            app.manage(Playback {
                send: player::worker(win.clone()),
                active: Mutex::new(None),
                wid,
                capabilities: inventory,
            });
            Ok(())
        })
        .on_window_event(|w, event| {
            if w.label() != "main" {
                return;
            }
            let app = w.app_handle();
            match event {
                WindowEvent::Moved(_) | WindowEvent::Resized(_) | WindowEvent::Focused(true) => {
                    if let Some(state) = app.try_state::<Playback>()
                        && state.active.lock().unwrap().is_some()
                        && let (Some(win), Some(video)) =
                            (app.get_webview_window("main"), app.get_window("video"))
                    {
                        sync(&win, &video);
                    }
                }
                WindowEvent::CloseRequested { .. } => {
                    stop(app, None);
                    app.exit(0);
                }
                _ => {}
            }
        })
        .build(tauri::generate_context!())
        .expect("Ferelix Desktop");
    app.run(|_app, _event| {
        #[cfg(windows)]
        if matches!(_event, tauri::RunEvent::Exit)
            && let Some(pending) = _app.try_state::<Mutex<Option<update::Pending>>>()
            && let Some(job) = pending.lock().unwrap().take()
        {
            let _ = job.install();
        }
    });
}
