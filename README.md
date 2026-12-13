# Kindertap for Home Assistant

Read today’s nursery diary in Home Assistant and look up previous days. This
unofficial integration connects to the Kindertap parent portal, including the
Crescere Insieme portal. It uses the parent web client’s sign-in and diary requests.
It has been tested with simulated Kindertap responses on Home Assistant Core
2024.12.5. Live sign-in and diary sync still need verification with a parent account.

## Install with HACS

1. Open **HACS** in Home Assistant. From the three-dot menu in the upper right,
   select **Custom repositories**.
2. Enter `https://github.com/esteve88/kindertap-home-assistant`, choose
   **Integration** as the type, and select **Add**.
3. Search HACS for **Kindertap**, open it, and select **Download**.
4. Restart Home Assistant. Open **Settings → Devices & services → Add integration**
   and select **Kindertap**.
5. Enter the portal hostname, such as `crescereinsieme.kindertap.com`, and the
   username and password you use to sign in as a parent. Home Assistant checks
   that the account can read a diary before completing setup.

If you already set up the earlier JSON-file version and want to switch to
portal sync, remove the old integration entry under **Devices & services**, then
add **Kindertap** again. The earlier entry can still use its local file if you
keep it.

The integration supports parent username and password sign-in. Accounts that
require an interactive verification code, SPID, or CIE need a sign-in flow this
version does not support.

## Browse the diary

Open **Kindertap Diary** in the Home Assistant sidebar. Choose a child and
date. Photos and diary entries load automatically. Attendance, meals, activities,
naps, changes, and notes appear on the same page. The page shows a message if the portal
returns an empty diary or the request fails.

If you're upgrading an existing installation, download the update in HACS,
restart Home Assistant, then refresh your Home Assistant page or app. Your
Kindertap credentials and existing entity IDs carry over.

Choose today's date to return to the live diary. Home Assistant refreshes
today's diary every five minutes. The bowel movement count and nap duration
sensors always show today's values for automations. A missing numeric
observation appears as unknown.

## Browse photos

Choose the child and date in **Kindertap Diary**. The gallery shows each photo
with its time when Kindertap provides one. Tap a thumbnail to open the viewer.
Swipe left or right, use **Previous** and **Next**, or press the left and right
arrow keys to browse without closing the viewer. Photos are sent to your browser
without adding them to Home Assistant media storage or Recorder.

The Crescere Insieme icon appears in the diary header. Home Assistant 2026.3 and
newer also use the bundled icon and logo in integration settings. The brand
images come from the [Crescere Insieme parent portal](https://crescereinsieme.kindertap.com/).

HACS can show a placeholder before installation or after removal. Its list
looks up integration icons through Home Assistant Brands. Kindertap’s icon is
bundled with the integration and becomes available to Home Assistant after
installation and restart.

## Uninstall and reinstall from scratch

Remove the Home Assistant integration before removing its code through HACS.

1. Go to **Settings → Devices & services → Kindertap** and choose **Delete** on
   the integration entry. Home Assistant removes its saved configuration,
   including the credentials, and removes its entity registrations. Kindertap
   clears its in-memory photo cache and asks Recorder, when enabled, to purge
   the history of the entities attached to that entry.
2. In **HACS → Kindertap**, open the menu and choose **Remove** to remove the
   installed integration files. Restart Home Assistant to unload the package
   and its HTTP routes from the running process.
3. To reinstall, download Kindertap through HACS again, restart Home Assistant,
   and add the integration with your parent credentials.

Backups made before removal can still contain configuration and diary history.
Browser downloads from earlier versions, dashboard edits you made yourself, and
any legacy `crescere_insieme_diary.json` file you created are separate files and
need to be removed where you saved them. Recorder removal is scoped to the
current registered entities. Home Assistant manages its own logs, database
storage, and temporary metadata for removed entities.

## Use the diary on another dashboard

Under **Settings → Devices & services → Kindertap → Entities**, each child has
a **Diary date** control and a **Diary** sensor. Use the date entity to change
the diary's selected day. In **Developer tools → States**, the diary's
`entries` attribute contains the records, and `entry_status` shows whether the
date has entries.

You can also add a **Markdown** card to display the selected day's attendance,
meals, and activities. Set its content to the example below and replace
`sensor.sample_diary` with the entity ID for your child.

```jinja
{% set diary = 'sensor.sample_diary' %}
{% set entries = state_attr(diary, 'entries') %}
### Diary · {{ states(diary) }}
{% if entries %}
{% if entries.arrival is defined %}**Arrival:** {{ entries.arrival }}{% endif %}
{% if entries.departure is defined %}**Departure:** {{ entries.departure }}{% endif %}
{% for key, label in [('snacks', 'Snack'), ('lunch', 'Lunch'), ('dinner', 'Dinner')] %}
{% for meal in entries.get(key, []) %}
**{{ label }}** {{ meal.get('start', '') }}{% if meal.get('end') %}–{{ meal.end }}{% endif %}
{% for food in meal['items'] %}
- {{ food.get('food', '') }}{% if food.get('amount') %} ({{ food.amount }}){% endif %}
{% endfor %}
{% endfor %}
{% endfor %}
{% for activity in entries.get('activities', []) %}
**Activity:** {{ activity.get('name', '') }} {{ activity.get('start', '') }}
{% endfor %}
{% elif state_attr(diary, 'entry_status') == 'no_entries' %}
No diary entries for this date.
{% else %}
Diary unavailable.
{% endif %}
```

To look up a date from a script or automation, copy `child_id` from the diary sensor’s attributes
under **Developer tools → States**. Under **Developer tools → Actions**, switch
to YAML mode and run the following with your child ID and date.

```yaml
action: crescere_insieme.get_diary
data:
  child_id: "12345"
  date: "2026-12-11"
```

The action returns the date and `entries`, or `entries: null` for a day with no
available diary. In an automation, set `response_variable` on the action to read
the result in subsequent steps.

Home Assistant stores the credentials in its integration configuration and may
include them in backups. Child names and diary attributes can also appear in Recorder history.
You can [exclude the diary entities from Recorder](https://www.home-assistant.io/integrations/recorder/#configure-filter).

- [HACS documentation](https://www.hacs.xyz/docs/faq/custom_repositories/)
- [Crescere Insieme parent portal](https://crescereinsieme.kindertap.com/)
