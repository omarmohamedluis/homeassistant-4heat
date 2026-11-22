# homeassistant-4heat

Home Assistant integration for pellet stoves with a Tiemme 4Heat WiFi module.
This fork adds an editable room temperature set point and register mappings for
the RedPod P0147.

### Installation with Marketplace (recommended)

Copy the URL of **this repository**:

```text
https://github.com/omarmohamedluis/homeassistant-4heat
```

1. In Home Assistant, open **Settings → Marketplace** (**Ajustes → Marketplace**).
2. Select **Add from link** (**Añadir desde enlace**, or custom link).
3. Paste the repository URL above and select **Add**. Connect your GitHub account
   if Marketplace asks you to. If a content type is requested, choose **Integration**.
4. Open the added repository and select **Install**.
5. Restart Home Assistant when prompted, then configure the integration below.

Marketplace will check this fork for future updates. For details, see the
[official custom repository instructions](https://www.home-assistant.io/integrations/marketplace/#custom-repositories).

If another fork of 4Heat is installed, Marketplace can block the installation
because both use the `4heat` domain. To start with a fresh setup, uninstall the
previous repository and its integration configuration, restart Home Assistant,
then install this fork. Deleting the previous configuration also removes its
devices and entities, so review any dashboards or automations that used them.

### Installation with HACS (Home Assistant 2026.10 and earlier)

Open **HACS → ⋮ → Custom repositories**, paste the same repository URL, choose
**Integration**, and add it. Download this fork and restart Home Assistant.

### Manual installation

Copy the contents of `custom_components/4heat` from this repository to
`<config_dir>/custom_components/4heat/`, then restart Home Assistant.

### Configuration

Open **Settings → Devices & services → Add integration**, search for **4Heat**, and
enter the WiFi module's IP address and a name for the stove. Reserving the module's
IP address in your router prevents it from changing.

### Room target temperature

After installing or updating this integration, restart Home Assistant. A **Room
target temperature** number entity (**Temperatura de demanda** in Spanish) appears on
the stove device when the module reports register `30138` or `20493`. Existing
sensor unique IDs are preserved, including those previously named `UN ...`.
Names that you customized in Home Assistant take precedence over integration names.

To change the set point, open **Settings → Devices & services → 4Heat → your
stove → Controls**, edit **Room target temperature**, and confirm the value.
This editable number is separate from the read-only temperature sensor. In Spanish,
look for **Ajustes → Dispositivos y servicios → 4Heat → tu estufa → Controles →
Temperatura de demanda**.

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

Only registers reported by the connected module create sensors. The raw code,
value and access marker remain available in the sensor attributes.

#### RedPod P0147 and room thermostat registers

| Code | Display name | Interpretation |
| --- | --- | --- |
| `20118` | Service counter | Service counter St; zero alone is not a maintenance alarm. |
| `20119` | Service time remaining | Hours until maintenance on the RedPod P0147, in h. |
| `20364` | Power Setting | Selected combustion power: 1–5 = P1–P5, 6 = Auto on the P0147. |
| `20493` | Room temperature set point | Writable room thermostat setting, in °C. |
| `20575` | Room fan setting | Convection fan setting: 1–5 manual, 6 = Auto on the P0147. Separate from combustion power. |
| `20614` | Ducted fan setting | Ducted fan setting: 1–5 manual, 6 = Auto on the P0147, if reported. |
| `30001` | State | Operating state, decoded to Off, Ignition, Run, Modulation, Standby, etc. |
| `30002` | Error | Current error code; 0 = no error. Decoded error descriptions are shown when known. |
| `30005` | Exhaust temperature | Flue gas temperature, in °C. |
| `30006` | Room temperature | Measured room temperature, in °C. |
| `30011` | Combustion power | Actual power level while running; other values can represent combustion phases. Kept numeric. |
| `30138` | Room target temperature | Thermostat set point readback, in °C. Written through `20493`. |

Read/write mapping, fan settings and `20119` were independently checked on a
[RedPod P0147](https://github.com/xcrittpm/ha-redpod-4heat#protocol).
The [original 4Heat protocol investigation](https://community.home-assistant.io/t/tiemme-4heat-stove-wifi-controller/374040?page=14)
also discusses the `20118` service counter. Meanings can vary with controller
firmware; confirm them against your display when using other stove models.
The P0147 manual specifies a maintenance reminder at 2100 operating hours.

#### Registers identified by the existing integration

These names and units are inherited from
[`SENSOR_TYPES` in const.py](custom_components/4heat/const.py). They apply to
different controller variants and have not all been validated on the P0147.
"Raw value" means that no unit or additional decoding is assigned by this integration.

| Code | Display name | Interpretation / unit used by the integration |
| --- | --- | --- |
| `20005` | Min Range of Boiler Thermostat | Minimum boiler thermostat range; raw value. |
| `20006` | Max Range of Boiler Thermostat | Maximum boiler thermostat range; raw value. |
| `20180`, `20199` | Boiler target | Boiler target temperature, in °C; register depends on the controller. |
| `20205` | Minimum Range of Boiler | Minimum boiler temperature range, in °C. |
| `20206` | Maximum Range of Boiler | Maximum boiler temperature range, in °C. |
| `20801` | Heating power | Heating power setting; raw value. |
| `21700` | Room termostat | Alternate room thermostat register, in °C. |
| `30003` | Timer | Timer value; raw value. |
| `30004` | Ignition | Ignition information; raw value. |
| `30007` | Inputs | Controller inputs; raw value. |
| `30008` | Combustion fan | Combustion fan setting; raw value. |
| `30009` | Heating fan output | Current heating fan output as reported by the board, shown as a raw value. |
| `30012` | Puffer temperature | Buffer tank temperature, in °C. |
| `30017` | Boiler water | Boiler water temperature, in °C. |
| `30020` | Water pressure | Water pressure, in mbar. |
| `30025` | Comb.FanRealSpeed | Actual combustion fan speed; units depend on the controller. |
| `30026` | Airstream | Airflow; the integration currently assigns m³/h. |
| `30033` | Exhaust depression | Flue gas depression, in Pa. |
| `30084` | Water pump | Water pump information; raw value. |
| `40016` | Outputs | Controller outputs; raw value. |
| `50001` | Auger on | Pellet auger information; raw value. |

#### Control commands

These are dedicated commands, rather than ordinary sensor settings:

| Code | Action |
| --- | --- |
| `30253` | Turn the stove on. |
| `30254` | Turn the stove off. |
| `30255` | Request an error reset / unblock. |

The normal command set sends these with marker `J` and value `1`. Limited/legacy
mode uses the older on/off commands and does not expose error reset.

On the P0147, combustion power `20364` has five manual levels: **1–5 = P1–P5**,
**6 = Auto**. The Power Setting sensor now displays **Auto** for `6`; the raw
number is still available in `num_val`. The existing `7 = Auto` label remains as
a legacy alias. Fan settings are kept numeric; their `6` also means Auto on the
P0147 and is independent of combustion power.

### Fan and combustion settings

On the P0147, **Power Setting** and **Room fan setting** show the selected
settings. For both, values 1–5 select a manual level and 6 selects Auto.
**Combustion power** shows the actual combustion level while the stove is
running. **Heating fan output** shows the room fan output as reported by the
board. The integration reads `30009` directly when the normal snapshot omits it.
On the P0147 it returned 171 in one sample and 190 in another while the fan
setting was Auto. The unit has yet to be verified on that model.

`20364`, `20575`, and `20614` are reported with the writable marker `B`.
To change a setting, open **Developer tools → Actions** and run
`4heat.set_value` with the corresponding sensor in the **Entity ID** field and
a supported **Value**. For example, select **Room fan setting** and enter `6`
to select Auto on the P0147. Use the **Room target temperature** control for
the set point. Writes were tested with a simulated module.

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

### Downloading diagnostics

Open **Settings → Devices & services → 4Heat**, then select **Download
diagnostics** from the integration entry's menu. The report queries the module
on demand and includes the live snapshot, preserving repeated register IDs.
It also checks the board product code and the schedule format and mode.
The report omits IP addresses, module IDs, and programmed times.

A RedPod P0147 replied with 22 readings in its normal snapshot. Direct queries
also returned the following values on that stove. These registers can be
available on request even when they are absent from the normal snapshot.

| Register | Observation on the RedPod P0147 |
| --- | --- |
| `20493` | Writable set point returned 28 °C, matching `30138`. |
| `30003` | Timer returned 60. Its role in the current phase still needs confirmation. |
| `30004` | Returned 1 while the stove was running. The value by itself cannot identify the ignition phase. |
| `30007` | Controller inputs returned 0. |
| `30008` | Combustion fan reference remained at 1918 across both samples. |
| `30009` | Heating fan reading was 171. Its unit still needs confirmation. |
| `30025` | Actual combustion fan reading changed from 1930 to 1910. Compare with the extractor RPM on the stove display. |
| `50001`, `50010` | Auger readings were 500 and 140. Their scaling and meaning on this controller still need confirmation. |
| `40007`, `40016` | Status readings were 0 and 1110. Their individual flags still need confirmation. |

The board reported product code `SYEVO0000559`. Section 9 of the
[4HEAT manual](https://www.tiemmeelettronica.com/docs/dmanl01000001-manuale-4heat/)
describes the product code as a control board identifier. The stove's commercial
model and physical serial number are available from its label. The local
schedule read returned the weekly format with mode 0 (disabled).

To investigate more codes, download a diagnostic report before and after
changing one normal user setting in the 4Heat app or on the stove display.
For readings already exposed as sensors, **Developer tools → States** shows
the `reading_id`, `marker`, `num_val` and `stove_id` attributes after the next
poll (about a minute). Also compare
`20119` while running and after the stove is fully off: a service countdown
changes slowly and persists when off; RPM follows the extractor. Avoid inferring
units from a single sample or writing to unknown registers.

For firmware identification on the P0147, the manual's **Info usuário** menu
(section 11.3.13, printed pages 45–47) shows separate display and electronic-board
firmware versions. The board version is the useful one for register differences.
The board firmware reported for this installation is `fy5r0200000105.40`.
The diagnostics report includes the board product code when it is available.

### Development checks

The automated tests were run with **Home Assistant Core 2026.11.2 and
Python 3.14.8**. Home Assistant is pinned to that release in `requirements-test.txt`;
it requires **Python 3.14.2 or later**.

On Linux, create a virtual environment with a supported Python version and run:

```sh
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
```

Tests use Home Assistant's real entity classes and a TCP server on loopback with
an automatically assigned port; they do not contact a physical stove.

BETA * BETA * BETA - Not finished yet - BETA * BETA * BETA

### Todo:
- [x] Monitorig of all status values
- [ ] Discover more sensor meanings
- [x] Read the control board product code
- [ ] Identify the commercial model and physical serial number automatically
- [x] Add Service to set value like target temp
- [x] Add Icons


