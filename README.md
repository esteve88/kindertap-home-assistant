# Crescere Insieme for Home Assistant

This custom integration reads a local JSON diary snapshot. It needs a populated
snapshot to show your nursery data. **Automatic Crescere Insieme login and sync
are pending verification of an account-scoped data source.**

Apple's listing for Develia's Crescere Insieme app (ID 6467977837) describes
arrival and departure, communications, activities, snacks, lunch, naps, diaper
changes, and health observations. The app also has a separate gallery, attendance
PIN, and push notifications. The snapshot can represent the daily diary fields.
Develia documents family access through Kindertap. A parent account has
confirmed that the same diary is visible at the Crescere Insieme tenant.
The signed-in diary format and automatic authentication still need verification.

- [Crescere Insieme App Store listing](https://apps.apple.com/it/app/crescere-insieme-app/id6467977837)
- [Kindertap daily diary documentation](https://www.kindertap.com/en/features/daily-diaries-app/)
- [Crescere Insieme parent portal](https://crescereinsieme.kindertap.com/)

## Install and try the example

The integration was tested on Home Assistant Core 2024.12.5. You need write
access to the Home Assistant configuration directory, the directory containing
`configuration.yaml` (usually `/config` on Home Assistant OS).

1. On GitHub, choose **Code → Download ZIP** and extract the archive.
2. Copy the extracted `custom_components/crescere_insieme` directory into your
   Home Assistant configuration directory. Create `custom_components` if needed.
3. Copy `example_diary.json` next to `configuration.yaml` and rename the copy
   to `crescere_insieme_diary.json`. To try today's sensors, change the example's
   date key to today's date (`YYYY-MM-DD`) in Home Assistant's time zone.
4. Restart Home Assistant. Open **Settings → Devices & services → Add integration**,
   search for **Crescere Insieme**, and submit the setup dialog.
5. Open the integration in **Devices & services** to find the diary, bowel
   movement count, and nap duration sensors. Replace the sample with a local
   snapshot of your diary when ready.

Your Home Assistant configuration directory should look like this:

```text
configuration.yaml
crescere_insieme_diary.json
custom_components/
└── crescere_insieme/
    ├── __init__.py
    └── manifest.json
    …
```

If the integration is missing from the picker, verify the manifest path above
and restart Home Assistant. If setup reports an unreadable file, verify the
snapshot's name and that Home Assistant can read it. If the sensors are
`unknown`, check whether the snapshot has an entry for today's date.

If a separate process writes the snapshot, have it write a temporary file
in the same directory and rename it over the previous snapshot when the
write is complete.

The integration checks the local file every minute. It adds a diary sensor, a
bowel movement count sensor, and a nap duration sensor for each child. The diary
sensor shows the current date when an entry exists, with that day's details in
its `entries` attribute. Missing counts remain unknown. A recorded zero is
displayed as zero. Use stable local child IDs to preserve entity identity and
short aliases as labels for the entities.

To read a previous day, run this in **Developer tools → Actions** using YAML mode.

```yaml
action: crescere_insieme.get_diary
data:
  child_id: child-1
  date: "2026-12-11"
```

The response contains the requested date and an `entries` object, or
`entries: null` if there is no diary for that day. In scripts and automations,
set `response_variable` on the action to use the result in subsequent steps.

## Snapshot format

The root object has `"version": 1` and a `children` array. Each child has a
unique string `id`, a display `label`, and a `days` object keyed by local date
(`YYYY-MM-DD`). Each day's object preserves arbitrary JSON diary fields.
`bowel_movements` and `nap_minutes` are optional non-negative integers.
This format is defined by the integration. The fictional example shows how
to represent the parent portal's diary cards:

| Diary card | Snapshot fields |
| --- | --- |
| Entrata and uscita | `arrival` and `departure` in local `HH:MM` |
| Spuntino and pranzo | `snacks` and `lunch` sessions with local `start` and `end`, plus `items` with `food` and `amount` |
| Attività | `activities` with the activity `name`, `start`, and `end` |
| Riposo and cambi | `naps` and `diaper_changes`, with optional numeric totals for the sensors |

Meal amounts can preserve the portal's wording, such as `Tutto`. Diary dates
displayed as `DD/MM/YYYY` in the portal are stored as `YYYY-MM-DD` in the
snapshot. Existing files can keep their current entry shapes because the
integration returns the diary fields as supplied.

Home Assistant can record sensor values and diary attributes in its database.
If you want diary data kept out of Recorder, add the integration's entity IDs to
your [Recorder exclusions](https://www.home-assistant.io/integrations/recorder/#configure-filter).
The snapshot itself is stored in the Home Assistant configuration directory and
can be included in backups.
