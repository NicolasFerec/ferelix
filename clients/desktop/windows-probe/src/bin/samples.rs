// Isolate the system decoder check from presentation, sound devices and WebView2.
use anyhow::{Result, bail};
use serde_json::json;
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
fn main() -> Result<()> {
    unsafe {
        RoInitialize(RO_INIT_MULTITHREADED)?;
        MFStartup(MF_VERSION, MFSTARTUP_FULL)?;
    }
    for entry in std::fs::read_dir("signals")? {
        let entry = entry?;
        let name = entry.file_name().to_string_lossy().to_string();
        if name == "SHA256SUMS" {
            continue;
        }
        let path = HSTRING::from(std::env::current_dir()?.join(entry.path()).as_os_str());
        let mut row = json!({"file":name});
        for key in ["audio", "video"] {
            row[key] = match sample(&path, key == "audio") {
                Ok(n) => json!(n),
                Err(e) => json!(e.to_string()),
            };
        }
        println!("{row}");
    }
    unsafe {
        MFShutdown()?;
    }
    Ok(())
}
