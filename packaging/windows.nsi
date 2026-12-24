; Per-user installer: no administrator rights needed.
; The folder and the program keep the name from before 0.14. The firewall of Windows and the list of programs
; that start with it know the app by that path.
Unicode true
!include MUI2.nsh
!include FileFunc.nsh
!include LogicLib.nsh
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Sidestep"

Name "Rybbon"
OutFile "..\dist\Rybbon-Setup.exe"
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

; Its file stays locked for a moment after it closed. Give up after 15 seconds.
!macro DELETE_PROGRAM
  StrCpy $0 0
  wait:
    Delete "$INSTDIR\Sidestep.exe"
    IfFileExists "$INSTDIR\Sidestep.exe" 0 gone
    IntOp $0 $0 + 1
    Sleep 250
    IntCmp $0 60 gone wait gone
  gone:
!macroend

Section
  ; Stop a running copy so its files can be replaced.
  IfFileExists "$INSTDIR\Sidestep.exe" 0 +2
    ExecWait '"$INSTDIR\Sidestep.exe" --quit'
  !insertmacro DELETE_PROGRAM
  RMDir /r "$INSTDIR\_internal"
  SetOutPath "$INSTDIR"
  File /r "..\dist\Sidestep\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  Delete "$SMPROGRAMS\Sidestep.lnk"
  Delete "$DESKTOP\Sidestep.lnk"
  CreateShortcut "$SMPROGRAMS\Rybbon.lnk" "$INSTDIR\Sidestep.exe"
  CreateShortcut "$DESKTOP\Rybbon.lnk" "$INSTDIR\Sidestep.exe"
  ; Icons have changed: SHCNE_ASSOCCHANGED
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
  WriteRegStr HKCU "${KEY}" "DisplayName" "Rybbon"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\Sidestep.exe"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
  ; Started by the app itself to update: open the new version again.
  ${GetParameters} $1
  ClearErrors
  ${GetOptions} $1 "/UPDATE" $2
  IfErrors done
  ClearErrors
  ${GetOptions} $1 "/HIDDEN" $2
  IfErrors shown
    Exec '"$INSTDIR\Sidestep.exe" --hidden'
    Goto done
  shown:
    Exec '"$INSTDIR\Sidestep.exe"'
  done:
SectionEnd

Section Uninstall
  ExecWait '"$INSTDIR\Sidestep.exe" --quit'
  ; The extra screen, if it came with Rybbon. Only an administrator can remove it, so Windows asks.
  SetRegView 64
  ReadRegStr $0 HKLM "SOFTWARE\MikeTheTech\VirtualDisplayDriver" "VDDPATH"
  SetRegView lastused
  ${If} $0 == "$PROGRAMFILES64\Rybbon Display"
    ExecShellWait "runas" "$INSTDIR\Sidestep.exe" "--remove-display"
  ${EndIf}
  !insertmacro DELETE_PROGRAM
  Delete "$SMPROGRAMS\Rybbon.lnk"
  Delete "$DESKTOP\Rybbon.lnk"
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Sidestep"
  DeleteRegKey HKCU "${KEY}"
  ; The camera that other programs see.
  DeleteRegKey HKCU "Software\Classes\CLSID\{5B1D2C7E-93A4-4E0B-8C56-2F7A61D0E9B3}"
  DeleteRegKey HKCU "Software\Classes\CLSID\{860BB310-5D01-11D0-BD3B-00A0C911CE86}\Instance\Rybbon Camera"
  DeleteRegKey HKCU "Software\Classes\CLSID\{860BB310-5D01-11D0-BD3B-00A0C911CE86}\Instance\Sidestep Camera"
  RMDir /r "$LOCALAPPDATA\Sidestep Camera"
SectionEnd
