# homeassistant-4heat

Home Assistant integration for pellet stoves with a Tiemme 4Heat WiFi module,
including an editable room temperature set point and an optional four-button
RedPod P0147 profile. Enable the profile in the entry's **Configure** menu for
power and AIR selectors, combustion phase, estimated fan level, the Er01
alarm and PELL/UEnt readings. Recipe editing is disabled by default.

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


