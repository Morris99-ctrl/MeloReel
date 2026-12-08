Unicode True

!include "MUI2.nsh"

!ifndef APP_VERSION
  !define APP_VERSION "0.6.0"
!endif

!define APP_NAME "MeloReel"
!define APP_PUBLISHER "MeloReel Contributors"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\MeloReel"

Name "${APP_NAME}"
OutFile "..\dist\installer\MeloReel-Setup-${APP_VERSION}-x64.exe"
InstallDir "$LOCALAPPDATA\Programs\MeloReel"
InstallDirRegKey HKCU "Software\MeloReel" "InstallDir"
RequestExecutionLevel user
SetCompressor zlib
SetOverwrite on
ShowInstDetails show
ShowUninstDetails show

!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\MeloReel.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Launch MeloReel"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Section "MeloReel" SEC_MAIN
  ; Remove the previous bundle first so obsolete Qt/Python DLLs cannot survive an upgrade.
  ; User library data is stored separately under %LOCALAPPDATA%\\MeloReel.
  RMDir /r "$INSTDIR"
  CreateDirectory "$INSTDIR"
  SetOutPath "$INSTDIR"
  File /r "..\dist\MeloReel\*.*"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateDirectory "$SMPROGRAMS\MeloReel"
  CreateShortcut "$SMPROGRAMS\MeloReel\MeloReel.lnk" "$INSTDIR\MeloReel.exe"

  WriteRegStr HKCU "Software\MeloReel" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "${APP_PUBLISHER}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\MeloReel.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" "$\"$INSTDIR\Uninstall.exe$\""
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  Delete "$SMPROGRAMS\MeloReel\MeloReel.lnk"
  RMDir "$SMPROGRAMS\MeloReel"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  DeleteRegKey HKCU "Software\MeloReel"

  ; Application data is deliberately outside $INSTDIR at
  ; %LOCALAPPDATA%\MeloReel. Never delete that user data during uninstall.
  RMDir /r "$INSTDIR"
SectionEnd
