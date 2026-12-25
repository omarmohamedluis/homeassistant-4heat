# homeassistant-4heat

Home Assistant integration for pellet stoves with a Tiemme 4Heat WiFi module,
including an editable room temperature set point and an optional four-button
RedPod P0147 profile. Enable the profile in the entry's **Configure** menu for
power and AIR selectors, measured temperatures, current combustion power,
estimated fan level and diagnostics. Version 0.9 polls every minute when off
and about every 10 seconds from startup through cooldown. Above 210 °C
exhaust temperature, it targets 2 seconds for six readings, including
the exhaust fan reference (`30008`) and reading (`30025`).
The controller's scale is unconfirmed, so both values are unitless.
PELL and UEnt appear under Configuration. Power, AIR, PELL and UEnt stay
available across operating phases and alarms when the module reports valid
writable settings. Review dashboard and automation IDs after updating.

The [native history card](https://github.com/omarmohamedluis/homeassistant-4heat/blob/master/examples/panel_diagnostico.yaml)
compares exhaust fan reference and reading on one graph. Other charts compare
combustion power and estimated fan level, room temperature and target, and
PELL and UEnt. State timelines show phase changes and alarms.
Adjust the example's Spanish entity IDs before adding the card to a dashboard.

### Installation with Marketplace

1. Copy this repository URL:

   ```text
   https://github.com/omarmohamedluis/homeassistant-4heat
   ```

2. Open **Settings → Marketplace → Add from link**
   (**Ajustes → Marketplace → Añadir desde enlace**, or custom link).
3. Paste the URL, add it as an **Integration** if requested, and install it.
4. Restart Home Assistant, then open **Settings → Devices & services → Add integration**,
   search for **4Heat**, and enter the module's IP address.

For HACS on older Home Assistant versions, add the same URL under
**HACS → ⋮ → Custom repositories**, choosing **Integration**.

See the [README](https://github.com/omarmohamedluis/homeassistant-4heat#readme)
for controls, identified registers, manual installation and development checks.


