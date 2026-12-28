@echo off
setlocal
"%~dp0bin\windows-x64\craft.exe" studio --root "%USERPROFILE%\Illustration Craft\Artwork"
if errorlevel 1 pause
