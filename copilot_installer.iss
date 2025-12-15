; Copilot Recruit Inno Setup script
; 使用 {commonpf} 以避免舊版 {pf} 的警告

[Setup]
AppName=Copilot Recruit
AppVersion=1.0
DefaultDirName={commonpf}\CopilotRecruit
DefaultGroupName=CopilotRecruit
OutputBaseFilename=CopilotRecruitInstaller
Compression=lzma
SolidCompression=yes

[Files]
; 將整個 PyInstaller 輸出資料夾複製到安裝目錄
; 主檔案與子資料夾
Source: "dist\CopilotRecruit\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs

; 明確包含 _internal（PyInstaller 內部 runtime 與 python DLL）
Source: "dist\CopilotRecruit\_internal\*"; DestDir: "{app}\_internal"; Flags: recursesubdirs createallsubdirs

; 若有其他特定 exe 名稱，請替換下一行的檔名

[Icons]
Name: "{group}\Copilot Recruit"; Filename: "{app}\CopilotRecruit.exe"

[Run]
Filename: "{app}\CopilotRecruit.exe"; Description: "啟動 Copilot Recruit"; Flags: nowait postinstall skipifsilent