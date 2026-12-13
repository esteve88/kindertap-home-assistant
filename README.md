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

## Diary sensors

Home Assistant refreshes today’s diary every five minutes. Each child has a
diary sensor with an `entries` attribute, a bowel movement count sensor, and a
nap duration sensor. Diary entries can include arrival and departure, meal times
and portions, activities, naps, diaper changes, and communications. A missing
entry or numeric observation appears as unknown. Child labels use local aliases.

To look up a different day, copy `child_id` from the diary sensor’s attributes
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
include them in backups. Diary attributes can also appear in Recorder history.
You can [exclude the diary entities from Recorder](https://www.home-assistant.io/integrations/recorder/#configure-filter).

- [HACS documentation](https://www.hacs.xyz/docs/faq/custom_repositories/)
- [Crescere Insieme parent portal](https://crescereinsieme.kindertap.com/)
