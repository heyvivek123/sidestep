; Per-user installer: no administrator rights needed.
Unicode true
!include MUI2.nsh
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Sidestep"

Name "Sidestep"
OutFile "..\dist\Sidestep-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Sidestep"
RequestExecutionLevel user
SetCompressor /SOLID lzma

!define MUI_ICON "icon.ico"
!define MUI_UNICON "icon.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\Sidestep.exe"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Section
  ; Stop a running copy so its files can be replaced.
  IfFileExists "$INSTDIR\Sidestep.exe" 0 +2
    ExecWait '"$INSTDIR\Sidestep.exe" --quit'
  RMDir /r "$INSTDIR\_internal"
  SetOutPath "$INSTDIR"
  File /r "..\dist\Sidestep\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\Sidestep.lnk" "$INSTDIR\Sidestep.exe"
  CreateShortcut "$DESKTOP\Sidestep.lnk" "$INSTDIR\Sidestep.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "Sidestep"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\Sidestep.exe"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
SectionEnd

Section Uninstall
  ExecWait '"$INSTDIR\Sidestep.exe" --quit'
  Delete "$SMPROGRAMS\Sidestep.lnk"
  Delete "$DESKTOP\Sidestep.lnk"
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\Sidestep.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Sidestep"
  DeleteRegKey HKCU "${KEY}"
SectionEnd
