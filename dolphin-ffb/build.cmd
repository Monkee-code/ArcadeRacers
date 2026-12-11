@echo off
rem Builds the Dolphin FFB fork (Release x64, Ninja) inside a VS 2022 x64 developer environment.
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
cd /d "%~dp0dolphin-ffb" || exit /b 1
if not exist "build\release\x64\build.ninja" (
  cmake --preset ninja-release-x64 || exit /b 1
)
cmake --build --preset ninja-build-release-x64 -- -k 0 || exit /b 1
echo BUILD OK
