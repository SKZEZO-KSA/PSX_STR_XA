# PSX STR XA

PlayStation STR video and XA audio tool for Windows by **SKZEZO**.

## Screenshots

### STR video preview

![PSX STR Studio playing an STR video](docs/screenshots/str-video-preview.png)

### XA audio tracks

![XA audio track selection and playback](docs/screenshots/xa-audio-tracks.png)

## Features

- Preview STR videos and XA/XAS audio clips.
- Browse and extract scenes from BIN/ISO and supported archives.
- Export video, images and WAV audio.
- Replace video and audio within the original sector allocation.
- Arabic and English interface with drag and drop.

## Run

Target Windows versions for the current x64 build:

- Windows 10 (64-bit)
- Windows 11 (64-bit)

Run `PSX_STR_XA.exe`. Startup has been checked on the development PC; separate testing on each Windows version is pending.

## Build

Requires Python 3.11 with Tk and matching MinGW-w64 GCC.

```powershell
python -m pip install -r source/requirements.txt PyInstaller
.\Build.ps1
```

Output: `PSX_STR_XA.exe`. No external FFmpeg required.

## Formats

Video import supports the application’s exported profiles. MOV/MP4 export is video only; AVI supports PCM audio. Replacement data must fit the original sector allocation.

## Author

SKZEZO
