; Bộ cài Xác Suất Xổ Số – Inno Setup 6
; Cài theo người dùng (không cần admin) vào %LOCALAPPDATA%\Programs\XSXS
; Dữ liệu người dùng ở %LOCALAPPDATA%\XSXS — bộ cài và trình cập nhật không xoá khi cài đè.
#ifndef AppVer
  #define AppVer "1.7"
#endif
#ifndef AppVerFull
  #define AppVerFull "1.7.0.0"
#endif
#ifndef DistDir
  #define DistDir "..\dist"
#endif
#ifndef OutDir
  #define OutDir "..\installer_out"
#endif
#define AppName "Xác Suất Xổ Số"
#define Publisher "Amli Kasa"
#define ExeName "XSXS.exe"

[Setup]
AppId={{C1E5E179-F794-475E-A82D-F56C4F32BA2D}
AppName={#AppName}
AppVersion={#AppVer}
AppVerName={#AppName} {#AppVer}
AppPublisher={#Publisher}
AppCopyright=© 2026 {#Publisher}
AppComments=Thống kê và kiểm chứng xác suất xổ số, chạy offline trên máy
VersionInfoVersion={#AppVerFull}
VersionInfoProductVersion={#AppVerFull}
VersionInfoCompany={#Publisher}
VersionInfoCopyright=© 2026 {#Publisher}
VersionInfoDescription=Bộ cài {#AppName} {#AppVer}
VersionInfoProductName={#AppName}
DefaultDirName={localappdata}\Programs\XSXS
UsePreviousAppDir=yes
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutDir}
OutputBaseFilename=XacSuatXoSo-Setup-{#AppVer}
SetupIconFile=..\branding\xsxs.ico
UninstallDisplayIcon={app}\{#ExeName}
UninstallDisplayName={#AppName} {#AppVer}
WizardStyle=modern
WizardImageFile=wiz_big.bmp
WizardSmallImageFile=wiz_small.bmp
Compression=lzma2/max
SolidCompression=yes
AppMutex=XSXSAppMutex
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=yes
LanguageDetectionMethod=none
SetupLogging=yes

[Languages]
; Vietnamese.isl: bản dịch không chính thức của memecoder, từ kho jrsoftware/issrc (giấy phép Inno Setup, xem InnoSetup-license.txt)
Name: "vi"; MessagesFile: "Vietnamese.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
vi.DelData=Xoá luôn dữ liệu xổ số và cài đặt của Xác Suất Xổ Số?%n%n%1%n%n(gồm xsxs.db — lịch sử đã tải hoặc nhập tay).%n%nChọn "Không" (No) để giữ lại cho lần cài sau. Cài bản mới hay cập nhật trong ứng dụng KHÔNG hỏi câu này và không xoá dữ liệu.
en.DelData=Also delete Xac Suat Xo So lottery data and settings?%n%n%1%n%n(includes xsxs.db — downloaded or manually entered history).%n%nChoose "No" to keep them for a later reinstall. Installing a new version or using in-app update does NOT ask this and does not delete data.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Xoá thư viện cũ trước khi chép bản mới (tránh tệp thừa từ bản trước)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#DistDir}\XSXS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\HUONG-DAN.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#ExeName}"; Comment: "Thống kê và kiểm chứng xác suất xổ số"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#ExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#ExeName}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
; cập nhật trong ứng dụng: bộ cài chạy im lặng với /RELAUNCH thì tự mở lại ứng dụng
Filename: "{app}\{#ExeName}"; Flags: nowait runasoriginaluser; Check: WantRelaunch

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\app"
Type: files; Name: "{app}\runtime_version.txt"
Type: dirifempty; Name: "{app}"

[Code]
function WantRelaunch(): Boolean;
begin
  Result := WizardSilent and (Pos('/RELAUNCH', Uppercase(GetCmdTail)) > 0);
end;

function WantDeleteData(): Boolean;
begin
  Result := Pos('/DELETEDATA', Uppercase(GetCmdTail)) > 0;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var Data: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Data := ExpandConstant('{localappdata}\XSXS');
    if DirExists(Data) then
    begin
      if WantDeleteData() then
        DelTree(Data, True, True, True)
      else if not UninstallSilent then
        if MsgBox(FmtMessage(CustomMessage('DelData'), [Data]), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
          DelTree(Data, True, True, True);
    end;
  end;
end;
