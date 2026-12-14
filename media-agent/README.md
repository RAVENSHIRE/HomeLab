# media-agent: Film-Assistent für das HomeLab

Du fragst *„Filme wie Get Rich or Die Tryin'“*. Der Assistent sucht passende Filme, prüft, was schon auf
**MANSCAVE** liegt, und sagt dir, wo du den Rest legal streamen, leihen oder kaufen kannst.
Videos, die du behalten darfst, speichert er als MP4 auf MANSCAVE. Jellyfin spielt alles auf TV, Handy und Laptop ab.

```
 Du: "Filme wie Get Rich or Die Tryin'"
        │
        ▼
┌──────── LXC media-agent (Python + Claude API) ───────────┐
│  find_similar(title)   → TMDB (Empfehlungen, ähnliche)   │
│  search_movies(query)  → TMDB-Suche                      │
│  where_to_watch(id)    → Streaming/Leihen/Kaufen         │
│  in_library(movies)    → liegt schon auf MANSCAVE?       │
│  download_video(url)   → yt-dlp, nur erlaubte Videos     │
└──────────────────────────────────────────────────────────┘
        │  NAS-Freigabe am Proxmox-Host gemountet, als Bind-Mount im LXC
        ▼
MANSCAVE  /mnt/manscave/media/Movies/Titel (Jahr) [tmdbid-…]/Titel (Jahr).mp4
        │
        ▼
LXC jellyfin → http://<ip>:8096
```

## Was gespeichert wird und was nicht

`download_video` lädt nur ein Video, wenn **alles** zutrifft:

- Die Seite steht in `DOWNLOAD_ALLOWED_DOMAINS` (Standard: YouTube, archive.org, Vimeo).
- Es ist **ein** einzelnes Video (keine Playlist, kein Kanal, kein Livestream).
- Es hat eine **Creative-Commons- oder Public-Domain-Lizenz**, **oder** es stammt von einem deiner eigenen
  Kanäle (`DOWNLOAD_ALLOWED_CHANNELS`).
- Du bestätigst den Download mit `j`.

Die Prüfung steckt im Code (`src/media_agent/downloader.py`), nicht nur in der Anweisung an Claude.
Ein komplett hochgeladener Kinofilm (zum Beispiel *Get Rich or Die Tryin'*) hat auf YouTube die
„Standard-YouTube-Lizenz“ und wird abgelehnt. Für solche Filme zeigt der Assistent stattdessen die legalen Angebote
(`where_to_watch`). Filme auf DVD oder Blu-ray, die dir gehören, kannst du mit MakeMKV und HandBrake selbst
nach `Movies/` kopieren. Ob das Rippen erlaubt ist, hängt von deinem Land ab.

Gut geeignet sind zum Beispiel gemeinfreie Filme auf archive.org wie
<https://archive.org/details/NightOfTheLivingDead1968ColorizedGeorgeA.Romero>.

---

## Einrichtung

### 0. Was du brauchst

| Was | Woher |
|---|---|
| Proxmox VE 9 (Debian 13) | siehe `../proxmox-usb/` |
| MANSCAVE-Freigabe per NFS oder SMB | auf dem NAS |
| Claude-API-Schlüssel | <https://platform.claude.com> → API Keys |
| TMDB-Zugang (kostenlos) | <https://www.themoviedb.org> → Konto → Einstellungen → API → **API Read Access Token** |

### 1. MANSCAVE am Proxmox-Host mounten

Repo auf den Proxmox-Host holen (zum Beispiel mit `git clone` oder per `scp`), dann als root:

```bash
cd HomeLab/media-agent/deploy/proxmox
# NFS:
./mount-manscave.sh nfs 192.168.1.20:/volume1/media
# oder SMB:
./mount-manscave.sh smb //192.168.1.20/media deinSMBuser
```

Das Skript trägt die Freigabe in `/etc/fstab` ein (vorher wird eine Sicherung angelegt), mountet sie unter `/mnt/manscave`
und legt `media/Movies` und `media/Videos` an.

**Schreibrechte:** Der Agent läuft im Container als Benutzer `media` (uid 1000). In einem unprivilegierten LXC
erscheint er auf dem Host als uid **101000**.
- **SMB:** Das Skript mountet bereits mit `uid=101000,gid=101000`. Es ist nichts weiter zu tun.
- **NFS:** Auf dem NAS alle Zugriffe auf einen Benutzer mit Schreibrecht abbilden
  (Synology: *Squash → Alle Benutzer zu admin zuordnen*; TrueNAS: *Mapall User*), oder auf dem NAS
  der uid 101000 Schreibrecht auf `media/` geben.

### 2. Container anlegen

```bash
./create-lxcs.sh            # Standard: CT 210 = media-agent, CT 211 = jellyfin
# Optionen: --agent-id 210 --jellyfin-id 211 --storage local-lvm --bridge vmbr0
```

Das Skript lädt die neueste Debian-13-Vorlage, legt zwei unprivilegierte Container mit MANSCAVE als Bind-Mount an,
installiert den Agenten (Python, ffmpeg, yt-dlp, Deno) und Jellyfin aus dem offiziellen Jellyfin-Repository.
Am Ende zeigt es die IP-Adressen an.

### 3. Schlüssel eintragen

```bash
pct enter 210
nano /etc/media-agent.env      # ANTHROPIC_API_KEY, TMDB_READ_TOKEN, WATCH_REGION, TMDB_LANGUAGE
```

Alle Einstellungen sind in `.env.example` erklärt. `WATCH_REGION` ist dein Land für die Streaming-Angebote
(`DE`, `CH`, `AT` …).

### 4. Jellyfin einrichten

1. `http://<jellyfin-ip>:8096` öffnen und den Assistenten durchklicken.
2. Bibliothek **Filme** → Inhaltstyp *Filme* → Ordner `/mnt/manscave/media/Movies`.
3. Optional: Bibliothek **Videos** → Inhaltstyp *Heimvideos und Fotos* → `/mnt/manscave/media/Videos`.
4. Damit neue Downloads sofort erscheinen: *Dashboard → API-Schlüssel → +*. Den Schlüssel
   als `JELLYFIN_API_KEY` und die Adresse als `JELLYFIN_URL` in `/etc/media-agent.env` eintragen.

---

## Benutzung

```bash
pct enter 210
su - media
media-agent                                   # Chat
media-agent "Filme wie Get Rich or Die Tryin'" # eine Frage, dann Ende
```

Beispiel (gekürzt):

```
you> Filme wie Get Rich or Die Tryin'
  · find_similar Get Rich or Die Tryin'
  · in_library 9 movies
1. 8 Mile (2002): Rapper kämpft sich aus Detroit nach oben ✅ auf MANSCAVE
2. Hustle & Flow (2005): Zuhälter in Memphis will Rapper werden
3. Notorious (2009): Biopic über The Notorious B.I.G.
…
you> Wo kann ich Hustle & Flow schauen?
  · where_to_watch tmdb …
Streaming: … · Leihen: Apple TV, Amazon Video · Kaufen: … (Quelle: JustWatch)
you> Speichere https://archive.org/details/NightOfTheLivingDead1968ColorizedGeorgeA.Romero
Download "Night of the Living Dead …" (…; open license: …/publicdomain/mark/1.0/)
  -> /mnt/manscave/media/Movies/Night of the Living Dead (1968) [tmdbid-…]/Night of the Living Dead (1968).mp4
Save it? [y/N] j
```

Optionen: `--yes` (ohne Rückfrage; die Lizenzregeln gelten trotzdem), `-v` (zeigt Tool-Aufrufe und Details),
`--env-file pfad`.

### Aktualisieren

Auf dem Proxmox-Host im Repo:

```bash
git pull
media-agent/deploy/proxmox/update-agent.sh 210
```

`/etc/media-agent.env` bleibt dabei erhalten.

---

## Fehlerbehebung

| Meldung | Ursache und Lösung |
|---|---|
| `Is MANSCAVE mounted?` | Freigabe am Host nicht gemountet, oder der Container ist vor dem NAS gestartet. Am Host `mount /mnt/manscave`, dann `pct reboot 210 211`. |
| `cannot write to /mnt/manscave/media/Movies` | Schreibrechte, siehe Schritt 1 (uid 101000). |
| `Sign in to confirm you're not a bot` | YouTube blockiert die IP-Adresse (häufig bei Rechenzentren und VPNs). Aus dem Heimnetz geht es meistens. Später nochmal versuchen. |
| `license is 'Standard YouTube License'` | Gewollt: Das Video ist nicht frei lizenziert. Eigene Kanäle in `DOWNLOAD_ALLOWED_CHANNELS` eintragen. |
| `This archive.org item has these files` | Das archive.org-Objekt enthält mehrere Dateien. Eine der angezeigten URLs nehmen. |
| Film erscheint nicht in Jellyfin | Bibliothek scannen (*Dashboard → Bibliotheken → Scannen*), oder `JELLYFIN_API_KEY` eintragen. |
| `TMDB rejected the credentials` | `TMDB_READ_TOKEN` prüfen (das lange Token, beginnt mit `eyJ`). |

YouTube ändert seine Seiten oft. Falls Downloads von dort plötzlich scheitern, hilft meistens ein Update
(`update-agent.sh` installiert die neueste yt-dlp-Version).

---

## Technik

- **Claude:** Modell `claude-opus-5-5` mit `effort: medium` (`CLAUDE_EFFORT=low` ist günstiger). Die Tool-Schleife
  ist `src/media_agent/agent.py`. Lehnt das Modell eine Anfrage ab, wiederholt die API sie automatisch mit einem
  Ersatzmodell (`fallbacks: "default"`).
- **Ablage:** Jellyfin-Schema `Titel (Jahr) [tmdbid-N]/Titel (Jahr).mp4`. Die TMDB-ID sorgt dafür, dass Jellyfin
  den richtigen Film zuordnet. Andere Videos landen in `Videos/<Kanal>/<Titel> [id].mp4`.
- **Downloads:** Bestes MP4-Format, mit ffmpeg zu MP4 zusammengeführt. Zwischendateien liegen lokal in
  `/var/tmp/media-agent` und kommen erst fertig auf MANSCAVE.
- **Tests:** `pip install -e '.[test]' && pytest`. Claude, TMDB und yt-dlp werden dabei simuliert, es entstehen
  keine Kosten.

Dieses Produkt nutzt die TMDB-API, ist aber nicht von TMDB unterstützt oder zertifiziert.
Streaming-Angebote stammen von JustWatch.
