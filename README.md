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

1. Copy the included `custom_components/crescere_insieme` directory into your
   Home Assistant configuration directory under `custom_components`.
2. Copy `example_diary.json` into the configuration directory (next to
   `configuration.yaml`) and name it `crescere_insieme_diary.json`. To see sample
   values in the sensors, change the example date to today's date in Home
   Assistant's time zone.
3. Restart Home Assistant and add **Crescere Insieme** under **Settings →
   Devices & services → Add integration**.
4. Replace the sample file with your normalized diary. If a separate process
   writes this file, have it write a temporary file in the same directory and
   rename it over the previous snapshot when the write is complete.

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
