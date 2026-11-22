# homeassistant-4heat

Home Assistant Component for 4heat stove devices

<a href="https://www.buymeacoffee.com/zauberertz" target="_blank"><img height="41px" width="167px" src="https://cdn.buymeacoffee.com/buttons/default-blue.png" alt="Buy Me A Coffee"></a>

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg?style=for-the-badge)](https://github.com/custom-components/hacs)

### Installation

Copy this folder to `<config_dir>/custom_components/4heat/`.

### HACS
Search for 4Heat

### Configuration

The integration is configurated via UI

### Room target temperature

After updating `custom_components/4heat`, restart Home Assistant. A **Room target
temperature** number entity (**Temperatura de demanda** in Spanish) appears on
the stove device when the module reports register `30138` or `20493`. Existing
sensor unique IDs are preserved, including those previously named `UN ...`.
Names that you customized in Home Assistant take precedence over integration names.

To change the set point, open **Settings → Devices & services → 4Heat → your
stove → Controls**, edit **Room target temperature**, and confirm the value.
This editable number is separate from the read-only temperature sensor. In Spanish,
look for **Ajustes → Dispositivos y servicios → 4Heat → tu estufa → Controles →
Temperatura de demanda**. These local changes must be copied to Home Assistant's
`custom_components/4heat` folder and Home Assistant restarted before they appear.

The control accepts whole degrees from **5 to 40 °C**, the range documented in
the RedPod P0147 manual (Mod.845-F, section 11.3.1). It reads `30138` (falling back
to `20493` when unavailable) and writes **`20493`**, never the read-only `30138`.
It requests fresh readings after an acknowledged write; an error is reported if
the module rejects the command or cannot be reached. Changing the set point does
not change the stove's power mode or send an on/off command.

The P0147 manual describes thermostat regulation in automatic mode: it reduces
power after reaching 1 °C above the set point. Manual mode keeps the selected
power. The set point alone does not guarantee that a stove in manual mode will
stop or modulate.

### Identified registers

| Code | Display name | Interpretation |
| --- | --- | --- |
| `30138` | Room target temperature | Thermostat set point readback, in °C. |
| `20493` | Room temperature set point | Writable room thermostat setting, in °C. |
| `20575` | Room fan setting | Convection fan setting, separate from combustion power `20364`. |
| `20614` | Ducted fan setting | Ducted fan setting, if supported by the stove. |
| `20118` | Service counter | Service counter St; zero alone is not a maintenance alarm. |
| `20119` | Service time remaining | Hours until maintenance on the RedPod P0147. |

Read/write mapping, fan settings and `20119` were independently checked on a
[RedPod P0147](https://github.com/xcrittpm/ha-redpod-4heat#protocol).
The [original 4Heat protocol investigation](https://community.home-assistant.io/t/tiemme-4heat-stove-wifi-controller/374040?page=14)
also discusses the `20118` service counter. Meanings can vary with controller
firmware; confirm them against your display when using other stove models.
The P0147 manual specifies a maintenance reminder at 2100 operating hours.

On the P0147, combustion power `20364` has five manual levels: **1–5 = P1–P5**,
**6 = Auto**. The Power Setting sensor now displays **Auto** for `6`; the raw
number is still available in `num_val`. The existing `7 = Auto` label remains as
a legacy alias. Fan settings are kept numeric; their `6` also means Auto on the
P0147 and is independent of combustion power.

### Error switch

The **Error** switch shows **On** when the error code `30002` is nonzero and
**Off** when it is zero. Turning it **Off** sends the stove's **reset/unblock**
command (`30255`) and requests fresh readings. It is an acknowledgement attempt:
the error remains active if its cause persists, such as an open door. Turning
this switch **On** only refreshes its state; it does not generate an error.
This reset is separate from resetting the maintenance hours counter.

### Registers still under investigation

`30046`, `30139`, `30142`, `30143`, `20369` and `20570` remain unknown. In
particular, `30142=10` and `30143=40` are not sufficient evidence that they are
thermostat limits and are not used to set the control's bounds.

To investigate more codes, compare the original 4Heat app/display with
**Developer tools → States** in Home Assistant. Sensors expose `reading_id`,
`marker`, `num_val` and `stove_id` attributes. Change one normal user setting at a
time in the app (target temperature, room fan or ducted fan), wait for the next
poll (about a minute), and record which raw values changed. Also compare
`20119` while running and after the stove is fully off: a service countdown
changes slowly and persists when off; RPM follows the extractor. Avoid inferring
units from a single sample or writing to unknown registers.

For firmware identification on the P0147, the manual's **Info usuário** menu
(section 11.3.13, printed pages 45–47) shows separate display and electronic-board
firmware versions. The board version is the useful one for register differences.
The board firmware reported for this installation is `fy5r0200000105.40`;
the new controls still need validation on the physical stove.

### Development checks

On Linux with Python 3.13, install `requirements-test.txt` in a virtual environment
and run `python -m unittest discover -s tests -v`. Tests use Home Assistant's real
entity classes and a TCP server on loopback with an automatically assigned port;
they do not contact a physical stove.

BETA * BETA * BETA - Not finished yet - BETA * BETA * BETA

### Todo:
- [x] Monitorig of all status values
- [ ] Discover more sensor meanings
- [ ] Find a way to get model and serial
- [x] Add Service to set value like target temp
- [x] Add Icons


