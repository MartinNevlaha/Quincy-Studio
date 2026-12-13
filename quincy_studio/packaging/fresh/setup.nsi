Target amd64-unicode
SetCompressor /SOLID zlib
RequestExecutionLevel user
!include MUI2.nsh

Name "Quincy Studio ${VERSION}"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\Quincy Studio"
InstallDirRegKey HKCU "Software\Quincy Studio" "InstallDir"
!define MUI_ABORTWARNING
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Slovak"

Section "Quincy Studio"
    InitPluginsDir
    SetOutPath "$INSTDIR"
    File /r "${BUNDLE}\*"
    SetOutPath "$PLUGINSDIR"
    File /oname=setup-python.exe "${PYTHON_SETUP}"
    DetailPrint "Pripravujem Python z python.org…"
    ExecWait '"$PLUGINSDIR\setup-python.exe" "$INSTDIR\python-3.13.17"' $0
    StrCmp $0 0 +2
    Goto setup_failed

    DetailPrint "Sťahujem súčasti Studia a FLUX.2 Klein z Hugging Face (5 GB)…"
    SetOutPath "$INSTDIR"
    ExecWait '"$INSTDIR\python-3.13.17\python.exe" -I "$INSTDIR\app\quincy_studio\packaging\fresh\bootstrap.py" --prepare' $0
    StrCmp $0 0 +2
    Goto setup_failed

    WriteUninstaller "$INSTDIR\Odinštalovať Studio.exe"
    CreateShortcut "$SMPROGRAMS\Quincy Studio.lnk" "$INSTDIR\python-3.13.17\pythonw.exe" '-I "$INSTDIR\app\quincy_studio\packaging\fresh\bootstrap.py"'
    WriteRegStr HKCU "Software\Quincy Studio" "InstallDir" "$INSTDIR"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\QuincyStudio" "DisplayName" "Quincy Studio"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\QuincyStudio" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\QuincyStudio" "UninstallString" '$\"$INSTDIR\Odinštalovať Studio.exe$\"'
    Goto done

    setup_failed:
    MessageBox MB_OK|MB_ICONEXCLAMATION "Inštalácia súčastí zlyhala. Skontrolujte voľné miesto na disku a pripojenie na internet a znova spustite inštalátor." /SD IDOK
    SetErrorLevel 1
    Quit
    done:
SectionEnd

Section "Uninstall"
    Delete "$SMPROGRAMS\Quincy Studio.lnk"
    RMDir /r "$INSTDIR\app"
    RMDir /r "$INSTDIR\python-3.13.17"
    Delete "$INSTDIR\Odinštalovať Studio.exe"
    RMDir "$INSTDIR"
    DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\QuincyStudio"
    DeleteRegValue HKCU "Software\Quincy Studio" "InstallDir"
    DeleteRegKey /ifempty HKCU "Software\Quincy Studio"
SectionEnd
