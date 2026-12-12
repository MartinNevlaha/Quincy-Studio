Target amd64-unicode
SetCompressor /SOLID zlib
RequestExecutionLevel user

!include MUI2.nsh

Name "Quincy Studio"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\Quincy Studio"
InstallDirRegKey HKCU "Software\Quincy Studio" "InstallDir"

!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\quincy-studio-sk-full.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Spustiť Quincy Studio"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Slovak"

Section "Quincy Studio"
    SetOutPath "$INSTDIR"
    File /r "${BUNDLE}\*"
    WriteUninstaller "$INSTDIR\Odinštalovať.exe"
    CreateShortcut "$SMPROGRAMS\Quincy Studio.lnk" "$INSTDIR\quincy-studio-sk-full.exe"
    WriteRegStr HKCU "Software\Quincy Studio" "InstallDir" "$INSTDIR"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\QuincyStudio" "DisplayName" "Quincy Studio"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\QuincyStudio" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\QuincyStudio" "UninstallString" '$\"$INSTDIR\Odinštalovať.exe$\"'
    WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\QuincyStudio" "NoModify" 1
    WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\QuincyStudio" "NoRepair" 1
SectionEnd

Section "Uninstall"
    Delete "$SMPROGRAMS\Quincy Studio.lnk"
    Delete "$INSTDIR\quincy-studio-sk-full.exe"
    Delete "$INSTDIR\Odinštalovať.exe"
    Delete "$INSTDIR\LICENSE"
    RMDir /r "$INSTDIR\_internal"
    RMDir "$INSTDIR"
    DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\QuincyStudio"
    DeleteRegValue HKCU "Software\Quincy Studio" "InstallDir"
    DeleteRegKey /ifempty HKCU "Software\Quincy Studio"
SectionEnd
