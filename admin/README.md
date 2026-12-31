# LiveFeed Admin (office)

A small web server. Office staff open it in a browser to add items and see the daily and monthly counts. The [Dashboard PC](../desktop/README.md) in the factory connects to it over the internet.

## Install on a server

You need a small Linux server (1 CPU, 1 GB RAM) with Docker, and a domain name that points to it. Ports 80 and 443 must be open. Certificates for https are made automatically by Caddy.

1. Copy this folder to the server.
2. Make the factory key: `docker compose run --rm --no-deps admin python -m server.app --new-key`
3. Make a file named `.env` beside `compose.yml`:

   ```
   ADMIN_DOMAIN=livefeed.example.com
   ADMIN_PASSWORD=at least 12 characters
   FACTORY_KEY=the key from step 2
   ```
4. Start it: `docker compose up -d --build`
5. In the factory, open the Dashboard: **Settings → LiveFeed Admin**, and enter `https://` with your domain, and the factory key.

Everyone in the office shares one password. Changing it signs everyone out. Keep the key and the password out of email and chat.

## Use

- **Items → New item**, then **Add a photo** and mark only the item. The factory PC reads the photo when its line is stopped, and the words it found appear here. Keep the flavour and the weight ticked.
- An item can also be taught on the belt at the factory, which works better than one photo.
- **Summary** shows the counts. A yellow note appears when the factory PC has not been heard from for five minutes.

## What is stored

Item names, item photos (place and time removed), required words and counts per day. No pictures of scanned items or of the conveyor.

## Backup

Everything is in one database. Copy it while the server is stopped:

```
docker compose stop admin
docker compose cp admin:/data ./backup
docker compose start admin
```

## Try it on one computer

```
pip install -r requirements-dev.txt
python -m pytest -q
```

Then set `ADMIN_LOCAL=1`, `ADMIN_PASSWORD` and `FACTORY_KEY`, run `python -m server.app` and open http://127.0.0.1:8080. In the Dashboard on the same computer, use that address.
