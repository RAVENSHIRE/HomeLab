# Proxmox-VE-USB-Stick

Ziel: Alles, was jetzt auf dem Stick liegt, wird in einen Ordner gesichert, der auf dem iPad erscheint.
Danach liegen auf dem Stick **nur** die Proxmox-VE-ISO und `rufus.exe`.

Stand 28.11.2026: neueste Version **Proxmox VE 9.3-1** (`proxmox-ve_9.3-1.iso`, 1,8 GB)
SHA256 `cc4fc97b9ac3a5712ad5b665195753571923a18e11f5c2ebb113fdc29a50bd36`

---

## Variante A: Windows-PC (automatisch)

1. Stick einstecken und den Laufwerksbuchstaben im Explorer nachsehen (z. B. `E:`).
2. `Prepare-ProxmoxStick.cmd` doppelklicken und den Buchstaben eingeben, z. B. `E`
   – oder in PowerShell:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\Prepare-ProxmoxStick.ps1 -DriveLetter E
   ```
3. Vor dem Löschen fragt das Skript noch einmal nach. Mit `J` bestätigen.

Ablauf des Skripts (der Stick wird erst verändert, wenn alles heruntergeladen und geprüft ist):

| Schritt | Prüfung |
|---|---|
| Neueste Proxmox-VE-ISO von `enterprise.proxmox.com` laden | SHA256 gegen die offizielle `SHA256SUMS` |
| Rufus (portable) vom offiziellen GitHub-Release laden | digitale Signatur von Akeo Consulting |
| Stick-Inhalt sichern | Anzahl der Dateien und Gesamtgröße stimmen überein |
| Stick leeren, ISO und Rufus daraufkopieren | SHA256 der ISO auf dem Stick |

**Sicherung → iPad:** Ist *iCloud für Windows* installiert, landet die Sicherung in
`iCloud Drive\USB-Stick-Backup_<Datum>`. Auf dem iPad ist sie dann in der **Dateien-App** unter
*iCloud Drive* zu finden. Ohne iCloud liegt sie in *Dokumente*; ein anderer Ort geht mit `-BackupPath "D:\Ordner"`.

Optionen: `-Version 9.2-1` (bestimmte Version), `-AllowFixedDrive` (für USB-SSDs, die Windows nicht als
Wechseldatenträger meldet), `-Confirm:$false` (ohne Rückfrage, z. B. für die Fernsteuerung).

---

## Variante B: nur mit dem iPad (von Hand)

> Das iPad kann nur auf Sticks mit **exFAT**, **FAT32** oder **APFS** schreiben. NTFS-Sticks kann es nur lesen.

1. **Stick anschließen** (USB-C direkt oder über einen Lightning-auf-USB-Adapter).
2. **Sichern:** *Dateien*-App → *Durchsuchen* → Stick antippen → `…` → *Auswählen* → *Alle auswählen* → *Kopieren*.
   Dann *Auf meinem iPad* → neuer Ordner `USB-Stick-Backup` → lange tippen → *Einsetzen*.
3. **Kontrollieren**, ob alles im Ordner angekommen ist. Erst dann auf dem Stick alles auswählen und *Löschen*.
4. **ISO laden:** In Safari
   <https://enterprise.proxmox.com/iso/proxmox-ve_9.3-1.iso> öffnen → *Laden*.
5. **Rufus laden:** In Safari <https://rufus.ie/de/> öffnen → Download **„Rufus … Portable“**.
6. **Auf den Stick verschieben:** *Dateien* → *Downloads* → beide Dateien auswählen → *Bewegen* → Stick.

---

## Danach: Stick bootfähig machen (an einem Windows-PC)

Die ISO als Datei auf dem Stick startet noch nicht. Rufus muss sie erst auf den Stick schreiben.
**Dabei wird der Stick gelöscht.** Deshalb gibt es die Sicherung.

1. Beide Dateien vom Stick auf den Desktop des PCs kopieren.
2. Rufus vom Desktop starten → *Laufwerk*: den Stick wählen → *Auswahl*: die ISO wählen → *START*.
3. Bei der Frage nach dem Schreibmodus **„Im DD-Image-Modus schreiben“** wählen (so empfiehlt es Proxmox).
4. Den PC, auf dem Proxmox laufen soll, vom Stick starten (Boot-Menü, meist `F11`, `F12` oder `Esc`).
