# Security and report privacy

Use the [private vulnerability reporting form](https://github.com/JakkuDev/VitaForge-Workbench/security/advisories/new) for security findings. Include the affected version and a minimal synthetic case. Keep credentials, private file paths, signed URLs and personal information out of issue text, attachments and screenshots.

The desktop workbench inspects PE and VPK files as data. The VPK validator reads the archive and stages only named metadata files in a temporary directory. The GUI enforces an inspection deadline and file-size limits. Run it as an ordinary user and open project folders under your control. The worker inherits your account's filesystem access. Remote or concurrently modified paths, modified manifests and symlinks can affect which files are read. The workbench does not impose an OS-level filesystem or network sandbox.

Project manifests and reports can include absolute paths, filenames, import names and source findings. Review exports before sharing them. Avoid opening reports from previous releases in a renderer that loads remote links or images until you have reviewed the contents.

The experimental Core accepts trusted locally built i386 ELF probe objects. Generated code and the standalone translation scripts run without a guest execution budget. Inspect inputs and use process limits if you are experimenting with probes.
