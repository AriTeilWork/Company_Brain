[Setup]
AppId=CompanyBrain.Desktop
AppName=Company Brain
AppVersion={#ReleaseVersion}
AppPublisher=Company Brain
DefaultDirName={localappdata}\Programs\Company Brain
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
OutputBaseFilename=Company-Brain-{#ReleaseVersion}-windows-x64-setup
SetupIconFile=..\Assets\company-brain.ico
UninstallDisplayIcon={app}\CompanyBrain.Client.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "{#PublishDir}\*"; DestDir: "{app}"; Excludes: "*.pdb"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Company Brain"; Filename: "{app}\CompanyBrain.Client.exe"
Name: "{userdesktop}\Company Brain"; Filename: "{app}\CompanyBrain.Client.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\CompanyBrain.Client.exe"; Description: "Launch Company Brain"; Flags: nowait postinstall skipifsilent
