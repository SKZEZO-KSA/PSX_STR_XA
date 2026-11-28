# PSX STR XA

PlayStation STR video and XA audio tool for Windows by **SKZEZO**.

## Screenshots

### STR video preview

![PSX STR Studio playing an STR video](docs/screenshots/str-video-preview.png)

### Driver 2 video preview

![Driver 2 STR video preview](docs/screenshots/driver2-video-preview.png)

### XA audio tracks

![XA audio track selection and playback](docs/screenshots/xa-audio-tracks.png)

## Features

- Preview STR videos and XA/XAS audio clips.
- Browse and extract scenes from BIN/ISO and supported archives.
- Export video, images and WAV audio.
- Replace video and audio within the original sector allocation.
- Arabic and English interface with drag and drop.

## Run

`PSX_STR_XA.exe` is the x64 build. Windows 10/11 x64 are the intended targets; startup was checked on the current Windows host only.

| System | Architecture | Build |
| --- | --- | --- |
| Windows 10 | x64 | Available |
| Windows 10 | x86 | Build script provided; EXE not built or tested yet |
| Windows 11 | x64 | Available; separate OS test pending |

Windows 11 has no 32-bit x86 edition.

## Build

Requires Python 3.11 with Tk and matching MinGW-w64 GCC.

```powershell
python -m pip install -r source/requirements.txt PyInstaller
.\Build.ps1
```

Output: `PSX_STR_XA.exe`. No external FFmpeg required.

## Build 32-bit

On a 64-bit Windows build machine with internet access:

```powershell
.\Build-x86.ps1
```

The script installs a private Python 3.11 x86 and Zig toolchain under `.build-tools`, then creates `PSX_STR_XA_x86.exe`. Existing tools can be supplied using `-Python` and `-Zig`. Application code is shared unchanged between architectures. The x86 build still needs a successful build and runtime validation.

## Formats

Video import supports the application’s exported profiles. MOV/MP4 export is video only; AVI supports PCM audio. Replacement data must fit the original sector allocation.

## Author

SKZEZO
