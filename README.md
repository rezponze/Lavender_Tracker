![Lavender Tracker dashboard](Lavender_Tracker.png)

# Lavender ISK, Fine, Wallet Raid, Ymir & Vargur Tracker

Zero-dependency Python + web dashboard that parses Pidgin/libpurple Jabber HTML chat logs, removes overlapping XMPP MUC history duplicates, and counts:

- How many times **Lavender** says `"give isk"` or `"gimme isk"` (plus optional `iskies`/variants in Inclusive mode)
- How many times **Lavender** says **idoru** gets `"fined"` or a `"fine"` (explicit mention on the same line in Strict mode, or also contextual `"your fine"` / `"his fine"` lines in Inclusive mode while excluding ordinary English uses like `"it's fine"` or `"will be fine"`)
- How many times **Lavender** wants to **raid the corp wallet** (direct raid/rob/steal/pillage/pilfer mentions targeting the corp wallet in Strict mode, including the `"radi"` typo; plus broader corp wallet/cash/funds/hangar variants in Inclusive mode)
- How many times **idoru** asks for a **Ymir** or a **Vargur**, counted separately (`"gib Ymir"` / `"give me a Ymir"` / `"where are my Ymirs"` in Strict mode, plus demands like `"make me three Ymirs"` or `"owes me two Ymirs"` in Inclusive mode)

## Run

```bash
python3 app.py --open
```

Then click **Choose Log** in the dashboard to pick one or more `.html`/`.htm` log files, pick a log folder, or load a local path on disk.

Options:
- `--port 8765` — change HTTP port
- `--log-dir /path/to/logs` — preload a log file or directory on startup (or set the `LAVENDER_LOG_DIR` environment variable)
- `--summary` — print counts directly to stdout without starting the server (requires `--log-dir` or `LAVENDER_LOG_DIR`)
