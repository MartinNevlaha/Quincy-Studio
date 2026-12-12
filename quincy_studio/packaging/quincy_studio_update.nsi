Target amd64-unicode
SetCompressor /SOLID zlib
RequestExecutionLevel user
!include MUI2.nsh
!include TextFunc.nsh

Name "Quincy Studio 0.9.1"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\Quincy Studio"
InstallDirRegKey HKCU "Software\Quincy Studio" "InstallDir"
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Slovak"

Var stage
Var failed

Function .onInit
    ReadRegStr $0 HKCU "Software\Quincy Studio" "InstallDir"
    StrCmp $0 "" needs_base
    StrCpy $INSTDIR $0
    ClearErrors
    FileOpen $1 "$INSTDIR\_internal\quincy-studio-version.txt" r
    IfErrors needs_base
    FileRead $1 $2
    FileClose $1
    ${TrimNewLines} "$2" $2
    StrCmp $2 "0.9.0" check_files needs_base
    check_files:
    IfFileExists "$INSTDIR\quincy-studio-sk-full.exe" 0 needs_base
    IfFileExists "$INSTDIR\_internal\models\quincyvision\quincyvision-345.onnx" 0 needs_base
    IfFileExists "$INSTDIR\_internal\licenses\quincyvision-training-data.txt" 0 needs_base
    Return
    needs_base:
    MessageBox MB_OK|MB_ICONEXCLAMATION "Táto aktualizácia vyžaduje nainštalované Quincy Studio 0.9.0." /SD IDOK
    SetErrorLevel 1
    Quit
FunctionEnd

!macro BackupAndReplace filename destination
    ClearErrors
    CopyFiles /SILENT /FILESONLY "${destination}\${filename}" "$stage\backup\${filename}"
    IfErrors apply_failed
    System::Call 'kernel32::MoveFileExW(w "$stage\${filename}", w "${destination}\${filename}", i 9) i.r0'
    StrCmp $0 "0" apply_failed
!macroend

!macro Restore filename destination
    IfFileExists "$stage\backup\${filename}" 0 +4
    System::Call 'kernel32::MoveFileExW(w "$stage\backup\${filename}", w "${destination}\${filename}", i 9) i.r0'
    StrCmp $0 "0" 0 +2
    StrCpy $failed "1"
!macroend

Section "Aktualizácia"
    ClearErrors
    GetTempFileName $stage "$INSTDIR"
    IfErrors create_failed
    Delete "$stage"
    CreateDirectory "$stage\backup"
    IfErrors create_failed
    SetOutPath "$stage"
    File "${BUNDLE}\quincy-studio-sk-full.exe"
    File "${BUNDLE}\quincyvision-345.onnx"
    File "${BUNDLE}\quincyvision-training-data.txt"
    File "${BUNDLE}\quincy-studio-version.txt"
    IfErrors apply_failed

    !insertmacro BackupAndReplace "quincy-studio-sk-full.exe" "$INSTDIR"
    !insertmacro BackupAndReplace "quincyvision-345.onnx" "$INSTDIR\_internal\models\quincyvision"
    !insertmacro BackupAndReplace "quincyvision-training-data.txt" "$INSTDIR\_internal\licenses"
    !insertmacro BackupAndReplace "quincy-studio-version.txt" "$INSTDIR\_internal"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\QuincyStudio" "DisplayVersion" "0.9.1"
    SetOutPath "$INSTDIR"
    RMDir /r "$stage"
    Goto complete

    apply_failed:
    StrCpy $failed "0"
    !insertmacro Restore "quincy-studio-version.txt" "$INSTDIR\_internal"
    !insertmacro Restore "quincyvision-training-data.txt" "$INSTDIR\_internal\licenses"
    !insertmacro Restore "quincyvision-345.onnx" "$INSTDIR\_internal\models\quincyvision"
    !insertmacro Restore "quincy-studio-sk-full.exe" "$INSTDIR"
    SetOutPath "$INSTDIR"
    StrCmp $failed "1" backup_left
    RMDir /r "$stage"
    create_failed:
    MessageBox MB_OK|MB_ICONEXCLAMATION "Aktualizáciu sa nepodarilo nainštalovať. Zatvorte Quincy Studio a spustite inštalátor znova." /SD IDOK
    SetErrorLevel 1
    Quit
    backup_left:
    MessageBox MB_OK|MB_ICONEXCLAMATION "Obnova sa nedokončila. Záloha pôvodných súborov zostala v priečinku $stage\backup." /SD IDOK
    SetErrorLevel 1
    Quit
    complete:
SectionEnd
