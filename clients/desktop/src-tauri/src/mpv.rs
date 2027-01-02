//! One owning thread. Only the public libmpv 2 ABI is used, including the OSD.
use anyhow::{Context, Result, ensure};
use libloading::Library;
use std::{
    ffi::{CStr, CString, c_char, c_void},
    ptr,
};
type Handle = *mut c_void;
#[repr(C)]
struct Event {
    kind: i32,
    error: i32,
    userdata: u64,
    data: *const i32,
}

pub enum Status {
    Waiting,
    Restart,
    Done,
    Eof,
    Failed,
    Loaded,
    Network,
}

pub struct Player {
    handle: Handle,
    destroy: unsafe extern "C" fn(Handle),
    property: unsafe extern "C" fn(Handle, *const c_char) -> *mut c_char,
    free: unsafe extern "C" fn(*mut c_void),
    command: unsafe extern "C" fn(Handle, *const *const c_char) -> i32,
    wait: unsafe extern "C" fn(Handle, f64) -> *const Event,
    _lib: Library,
}

impl Drop for Player {
    fn drop(&mut self) {
        // SAFETY: this is the unique owner, and _lib is still loaded.
        if !self.handle.is_null() {
            unsafe { (self.destroy)(self.handle) }
        }
    }
}

impl Player {
    pub fn new(probe: bool, pq: bool, passthrough: bool) -> Result<Self> {
        Self::create(probe, pq, passthrough, None)
    }
    pub fn create(probe: bool, pq: bool, passthrough: bool, wid: Option<u64>) -> Result<Self> {
        #[cfg(windows)]
        let file = std::env::current_exe()?.with_file_name("libmpv-2.dll");
        #[cfg(all(windows, target_arch = "x86_64"))]
        let optimized = std::is_x86_feature_detected!("avx2");
        #[cfg(not(windows))]
        let file = "libmpv.so.2";
        // SAFETY: symbols and argument lifetimes follow mpv/client.h. Resolve
        // everything before allocating the handle. No function pointer escapes.
        let (p, opt, init) = unsafe {
            #[cfg(all(windows, target_arch = "x86_64"))]
            let lib = if optimized {
                Library::new(file.with_file_name("libmpv-v3.dll")).or_else(|_| Library::new(file))
            } else {
                Library::new(file)
            };
            #[cfg(not(all(windows, target_arch = "x86_64")))]
            let lib = Library::new(file);
            let lib = lib.context("libmpv")?;
            let api =
                lib.get::<unsafe extern "C" fn() -> std::ffi::c_ulong>(b"mpv_client_api_version")?;
            let version = api();
            ensure!(version >> 16 == 2, "libmpv ABI");
            let opt = *lib
                .get::<unsafe extern "C" fn(Handle, *const c_char, *const c_char) -> i32>(
                    b"mpv_set_option_string",
                )?;
            let init = *lib.get::<unsafe extern "C" fn(Handle) -> i32>(b"mpv_initialize")?;
            let p = Self {
                destroy: *lib.get(b"mpv_terminate_destroy")?,
                property: *lib.get(b"mpv_get_property_string")?,
                free: *lib.get(b"mpv_free")?,
                command: *lib.get(b"mpv_command")?,
                wait: *lib.get(b"mpv_wait_event")?,
                handle: lib.get::<unsafe extern "C" fn() -> Handle>(b"mpv_create")?(),
                _lib: lib,
            };
            (p, opt, init)
        };
        ensure!(!p.handle.is_null(), "mpv_create");
        let set = |k: &str, v: &str| -> Result<()> {
            let key = CString::new(k)?;
            let val = CString::new(v)?;
            // SAFETY: mpv copies both strings before returning.
            ensure!(
                unsafe { opt(p.handle, key.as_ptr(), val.as_ptr()) } >= 0,
                "mpv option {k}"
            );
            Ok(())
        };
        for (k, v) in [
            ("config", "no"),
            ("load-scripts", "no"),
            ("ytdl", "no"),
            ("osc", "yes"),
            ("input-default-bindings", "yes"),
            ("input-vo-keyboard", "yes"),
            ("sub-auto", "no"),
            ("audio-file-auto", "no"),
            ("access-references", "no"),
            ("tls-verify", "yes"),
            (
                "demuxer-lavf-o",
                "protocol_whitelist=[http,https,tcp,tls,crypto]",
            ),
            ("title", "Ferelix"),
            ("force-media-title", "Ferelix"),
            ("vo", "gpu-next"),
            ("hwdec", "auto-safe"),
            ("idle", "yes"),
            ("cache-secs", "5"),
            ("demuxer-max-bytes", "32MiB"),
            ("demuxer-max-back-bytes", "4MiB"),
        ] {
            set(k, v)?;
        }
        // Some earlier ABI 2 builds accept only a boolean. Keep their default.
        let _ = set("target-colorspace-hint", "auto");
        if cfg!(windows) {
            set("gpu-context", "d3d11")?;
        } else if std::env::var_os("WAYLAND_DISPLAY").is_some() {
            set("gpu-context", "waylandvk")?;
        }
        if let Some(id) = wid {
            set("wid", &id.to_string())?;
            set("osc", "no")?;
            set("input-default-bindings", "no")?;
            set("input-vo-keyboard", "no")?;
            set("gpu-sw", "yes")?;
            #[cfg(target_os = "linux")]
            set("gpu-context", "x11egl")?;
        }
        if passthrough {
            set("audio-spdif", "ac3,eac3,dts,dts-hd,truehd")?;
        }
        if probe {
            set("ao", "null")?;
            set("geometry", "3840x2160")?;
        }
        if probe && pq {
            for (k, v) in [
                ("target-colorspace-hint", "yes"),
                ("target-prim", "bt.2020"),
                ("target-trc", "pq"),
                ("target-peak", "1000"),
            ] {
                set(k, v)?;
            }
        }
        // SAFETY: all options set, handle valid and not yet initialized.
        ensure!(unsafe { init(p.handle) } >= 0, "mpv_initialize");
        Ok(p)
    }
    pub fn get(&self, key: &str) -> String {
        let name = CString::new(key).unwrap();
        // SAFETY: null indicates an unavailable property. Copy and free the
        // NUL-terminated string with the allocator provided by this library.
        unsafe {
            let value = (self.property)(self.handle, name.as_ptr());
            if value.is_null() {
                return String::new();
            }
            let s = CStr::from_ptr(value).to_string_lossy().into_owned();
            (self.free)(value.cast());
            s
        }
    }
    pub fn send(&self, args: &[&str]) -> Result<()> {
        let strings = args
            .iter()
            .map(|s| CString::new(*s))
            .collect::<Result<Vec<_>, _>>()?;
        let mut argv: Vec<_> = strings.iter().map(|s| s.as_ptr()).collect();
        argv.push(ptr::null());
        // SAFETY: synchronous, NUL-terminated argument vector, backed by strings.
        ensure!(
            unsafe { (self.command)(self.handle, argv.as_ptr()) } >= 0,
            "mpv command {}",
            args[0]
        );
        Ok(())
    }
    pub fn poll(&self, timeout: f64) -> Status {
        // SAFETY: returned memory remains valid until the next wait. Only
        // MPV_EVENT_END_FILE carries mpv_event_end_file, starting with reason.
        unsafe {
            let event = &*(self.wait)(self.handle, timeout);
            match event.kind {
                1 => Status::Done,
                8 => Status::Loaded,
                // reason and error are the first two ints of mpv_event_end_file.
                7 if !event.data.is_null() && *event.data == 4 && *event.data.add(1) == -13 => {
                    Status::Network
                }
                7 if !event.data.is_null() && *event.data == 4 => Status::Failed,
                7 if !event.data.is_null() && *event.data == 0 => Status::Eof,
                7 if !event.data.is_null() && *event.data == 5 => Status::Restart,
                7 => Status::Done,
                21 => Status::Restart,
                _ => Status::Waiting,
            }
        }
    }
    pub fn codecs(&self) -> String {
        let count = self
            .get("decoder-list/count")
            .parse::<usize>()
            .unwrap_or_default();
        let names = (0..count)
            .map(|i| self.get(&format!("decoder-list/{i}/codec")))
            .filter(|s| !s.is_empty())
            .collect::<std::collections::BTreeSet<_>>();
        names.into_iter().collect::<Vec<_>>().join(",")
    }
}
