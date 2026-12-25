# homeassistant-4heat

Home Assistant integration for pellet stoves with a Tiemme 4Heat WiFi module.
This fork adds an editable room temperature set point and an optional profile for
the four-button RedPod P0147.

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

### Four-button RedPod P0147

After updating and restarting Home Assistant, open **Settings → Devices & services
→ 4Heat → Configure** on the existing entry. Enable **RedPod P0147 with four
buttons** and save. In Spanish, open **Ajustes → Dispositivos y servicios →
4Heat → Configurar → RedPod P0147 de cuatro botones**. The entry reloads in
place. Other stoves keep the generic profile by default.

**Upgrading to 0.9.** Restart Home Assistant after updating. Existing four-button
entries use [adaptive polling](#adaptive-polling) automatically. All entity IDs
and dashboard cards stay the same.

**Upgrading from 0.7 to 0.8.** Restart Home Assistant after the update.
Existing four-button entries automatically gain a read-only **Exhaust fan
reference** sensor (**Referencia del extractor** in Spanish). The existing
exhaust fan entity keeps its ID. To compare the signals, update the extractor
card using the [history example](examples/panel_diagnostico.yaml). Reference
history starts with the first recorded sample.

**Upgrading from before 0.7.** The four-button profile replaces the old sensor and
switch layout on the same entry. It removes redundant registry entries,
including the old error switch. Check entity IDs in your dashboard and
automations after the update. Names depend on the Home Assistant language.
The integration does not migrate history or rewrite automations.

On a P0147 with the full command set and the registers listed below,
the device shows **20 entities**.

| Section | Count | Entities |
| --- | ---: | --- |
| Controls | 4 | Power switch, room target temperature, combustion power selector, room fan selector (AIR) |
| Sensors | 8 | State, error, room temperature, exhaust temperature, current combustion power, estimated room fan level, exhaust fan reference and reading |
| Configuration | 3 | Pellet feed (PELL), combustion air (UEnt), error reset button |
| Diagnostics | 5 | Hours until service, service counter, hopper thermal protection (Er01), airflow, ducted fan setting |

The profile includes PELL and UEnt automatically. Updating removes the old
recipe editing option. Limited command mode omits the reset button. Six
unidentified registers remain available as hidden diagnostics. The profile
does not create a climate entity.

The selectors show the requested settings. The live power and fan sensors
show what the board reports while operating. The **State** sensor also
shows the reported settings in its
`combustion_setting`, `room_fan`, `pellet_recipe` and `air_recipe` attributes.
Missing or invalid readings leave the corresponding attributes empty.

Most panel entities expose `reading_id`, `marker`, `num_val` and `data_source`.
The latter describes how the displayed value was obtained.

| Source | Meaning |
| --- | --- |
| `direct` | Numeric reading from the module |
| `decoded` | Code translated to a label or a signed recipe step |
| `calculated` | Rule based on one or more readings |
| `estimated` | Level inferred from observed fan output values |
| `unknown` | Register with unconfirmed meaning |

**Safety.** Er01 is the pellet hopper thermostat protection on this model.
If it trips, leave the stove off and contact a service technician before
restarting, resetting or changing combustion settings. The manufacturer
lists inadequate ventilation, room fan failure and thermostat failure as
possible causes. See the [P0147 manual, Mod.845-G, section 16](https://welcome.red-pod.com/manuais/man-redpod-p0147-mod845-g-pt.pdf#page=65)
or printed page 63 of the Spanish edition. The reported fan output cannot
confirm physical airflow. The integration never resets an alarm automatically.

**Changing settings.** PELL and UEnt accept whole steps from −7 to +7 under
**Configuration**. Power and AIR accept levels 1–5 or Auto. See the
[four-button menu](https://welcome.red-pod.com/manuais/man-redpod-p0147-mod845-g-pt.pdf#page=58)
or printed pages 55–57 of the Spanish Mod.845-G manual.

These four controls are available whenever the module reports a recognized
writable value, including during startup, shutdown and alarms. Check any
automations that previously depended on controls becoming unavailable.
The integration checks the requested register, sends one write and verifies
the acknowledgement and readback. The board may reject a change. If the
write fails or the result is uncertain, Home Assistant reports an error
without retrying. Check the display before trying again. Acceptance confirms
the setting only. Follow the manufacturer's guidance for the operating
conditions. Enabling the profile sends no setting changes.

Panel readings have been checked on a physical P0147. Writes were tested
only against a simulated module. The profile usually reads one additional
batch per poll. If the main response omits power, AIR or the thermostat,
it requests the missing settings in a separate read.

### Adaptive polling

The four-button profile adjusts how often Home Assistant reads the module.
The targets below are measured from the start of one read to the next.

| Reported condition | Target interval | Data requested |
| --- | ---: | --- |
| Off | 60 s | Full snapshot |
| Starting, running, modulating or cooling down | 10 s | Full snapshot |
| Exhaust temperature above 210 °C during operation or cooldown | 2 s | Six live readings, with a full snapshot about every 10 s |

After a successful **Turn on** command, HA requests a fresh snapshot and uses
the 10 s interval even if the display still reads Off. This allowance expires
after a minute if startup never begins. A start from the physical panel or app
is detected on the next poll. **Turn off** keeps monitoring active while the
stove cools. Polling slows to once a minute when the panel reports Off, or
when it remains blocked after an alarm with both fan readings at zero and
the exhaust no longer above 210 °C.

The fast query reads state, error, exhaust temperature (`30005`), room fan
output (`30009`) and both extractor signals (`30008`, `30025`) together.
At 210 °C or below, regular polling resumes. The threshold only changes
sampling frequency. It never commands the stove or acknowledges an alarm.

Reads run sequentially. A slow reply can lengthen the interval. If the fast
request fails or returns incomplete data, HA requests a full snapshot and
waits a minute before trying fast reads again. Settings changes request a
full refresh. The generic profile keeps its one-minute interval.

### Native history charts

The four-button profile uses Home Assistant's built-in history graphs.
The [optional six-hour dashboard card](examples/panel_diagnostico.yaml)
combines charts and state timelines. It uses existing entities and sends
no commands. To add it, edit a dashboard, add a **Manual** card, paste
the entire YAML and adjust the Spanish `salon_pellets_` entity IDs to
match your installation. The integration leaves dashboards unchanged.

| History | What to compare |
| --- | --- |
| State timelines | Operating phase, error, Er01 protection and power switch |
| State timelines | Selected combustion power and room fan (AIR), including Auto |
| Level chart | Current combustion power and estimated fan level on a 0–5 scale |
| Room temperature chart | Room temperature and target temperature in °C |
| Exhaust fan chart | Board reference (`30008`, purple) and reported reading (`30025`, green) |
| Separate charts | Exhaust temperature and airflow, each on its own scale |
| Recipe chart | PELL and UEnt on a −7 to +7 scale |

Both temperatures, current combustion power, estimated fan level, both exhaust
fan signals and airflow use the [measurement state class](https://contributors.home-assistant.io/core/entities/sensor/)
for numeric graphs and long-term statistics when recorded. The target and
recipes are already numeric controls. Older recorded states are unchanged.

The four-button profile requests `30008` and `30025` in the same read-only
batch, including during shutdown. If the board rejects the fan and recipe
batch, the integration requests the previous set of registers
without `30008`. Missing readings become unavailable. A reported zero stays zero.

On the P0147, `30008` appears to be the controller's fan reference.
Both signals use raw values without an RPM unit. A difference between the
lines can help locate when the signals diverged. The graph alone cannot
distinguish a speed change from a feedback or measurement problem.

### Room target temperature

After installing or updating this integration, restart Home Assistant. A **Room
target temperature** number entity (**Temperatura de demanda** in Spanish) appears on
the stove device when the module reports register `30138` or `20493`. The RedPod
profile uses this one control for both the current set point and changes.

To change the set point, open **Settings → Devices & services → 4Heat → your
stove → Controls**, edit **Room target temperature**, and confirm the value.
The room temperature sensor still shows the measured temperature. In Spanish,
look for **Ajustes → Dispositivos y servicios → 4Heat → tu estufa → Controles →
Temperatura de demanda**.

The control accepts whole degrees from **5 to 40 °C**, the range documented in
the RedPod P0147 manual (Mod.845-F, section 11.3.1). It reads `30138` (falling back
to `20493` when unavailable) and writes **`20493`**, never the read-only `30138`.
It requests fresh readings after an acknowledged write; an error is reported if
the module rejects the command or cannot be reached. Changing the set point does
not change the stove's power mode or send an on/off command.

The thermometer shows measured room temperature. The thermostat with a gear
edits the set point. On models
with a working external radio controller, the radio thermostat can take
precedence over the internal panel. See Mod.845-G, Spanish edition, printed
pages 51 and 57. A successful readback alone cannot establish which thermostat
controls modulation.

### Identified registers

The following tables describe the protocol. A setting and its readback can
share one Home Assistant control.

#### RedPod P0147 and room thermostat registers

| Code | Display name | Interpretation |
| --- | --- | --- |
| `20118` | Service counter | Service counter St; zero alone is not a maintenance alarm. |
| `20119` | Service time remaining | Hours until maintenance on the RedPod P0147, in h. |
| `20185` | UEnt | Combustion air recipe, −7 to +7 menu steps. |
| `20189` | PELL | Pellet feed recipe, −7 to +7 menu steps. |
| `20364` | Power Setting | Selected combustion power: 1–5 = P1–P5, 6 = Auto on the P0147. |
| `20493` | Room temperature set point | Writable room thermostat setting, in °C. |
| `20575` | Room fan setting | Convection fan setting: 1–5 manual, 6 = Auto on the P0147. Separate from combustion power. |
| `20614` | Ducted fan setting | Ducted fan setting: 1–5 manual, 6 = Auto on the P0147, if reported. |
| `30001` | State | Operating state, decoded to Off, Ignition, Run, Modulation, Standby, etc. |
| `30002` | Error | Current error code; 0 = no error. Decoded error descriptions are shown when known. |
| `30005` | Exhaust temperature | Flue gas temperature, in °C. |
| `30006` | Room temperature | Measured room temperature, in °C. |
| `30008` | Exhaust fan reference | Apparent target reported by the board. Read-only, unit unconfirmed. |
| `30011` | Combustion power | Levels 1–5 in Run or Run M. The four-button profile checks the phase in `30001`. |
| `30025` | Exhaust fan | Reported fan reading. Compare with `30008` and the stove display. |
| `30138` | Room target temperature | Thermostat set point readback, in °C. Written through `20493`. |

Read/write mapping, fan settings and `20119` were independently checked on a
[RedPod P0147](https://github.com/xcrittpm/ha-redpod-4heat#protocol).
The [original 4Heat protocol investigation](https://community.home-assistant.io/t/tiemme-4heat-stove-wifi-controller/374040?page=14)
also discusses the `20118` service counter. Meanings can vary with controller
firmware; confirm them against your display when using other stove models.
The P0147 manual specifies a maintenance reminder at 2100 operating hours.

The [RS232 register notes](https://www.scribd.com/document/971022368/Comunicacion-4heat-RS232-Ingles)
identify PELL and UEnt. On the four-button unit, the display matched
`20189 = 65530` (−6) and `20185 = 3` (+3). This profile uses unsigned 16-bit
representations 65529–65535 for −7 through −1 and 0–7 for nonnegative steps.
Other encodings remain unavailable. These steps are not percentages.
`20908` is a separate reading and has no control here.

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
| `30009` | Heating fan output | Raw fan output on the generic profile. Estimated level on the four-button profile. |
| `30012` | Puffer temperature | Buffer tank temperature, in °C. |
| `30017` | Boiler water | Boiler water temperature, in °C. |
| `30020` | Water pressure | Water pressure, in mbar. |
| `30025` | Comb.FanRealSpeed | Actual combustion fan speed; units depend on the controller. |
| `30026` | Airstream | Airflow. The generic profile uses m³/h. The RedPod profile leaves the unit unset. |
| `30033` | Exhaust depression | Flue gas depression, in Pa. |
| `30084` | Water pump | Water pump information; raw value. |
| `40016` | Outputs | Controller outputs; raw value. |
| `50001` | Auger on | Pellet auger information; raw value. |

#### Control commands

The integration sends dedicated commands for these operations.

| Code | Action |
| --- | --- |
| `30253` | Turn the stove on. |
| `30254` | Turn the stove off. |
| `30255` | Request an error reset / unblock. |

The normal command set sends these with marker `J` and value `1`. Limited/legacy
mode uses the older on/off commands and does not expose error reset.

### Fan and combustion settings

On the four-button profile, the **Combustion power** and **Room fan (AIR)**
selectors use `1`–`5` and `auto`. The selectors replace the old Power Setting
and Room fan setting sensors. A reading of 6 means Auto for either control.

| Sensor | Display | State in templates |
| --- | --- | --- |
| State | Translated operating state | `off`, `run`, `modulation`, `standby`, etc. |
| Error | Translated fault with its code, or None | `none`, `er01`, `er44`, etc. |
| Current combustion power | Numeric level in Run or Run M, calculated zero in OFF | `1`–`5`, `0` or `unknown` |
| Estimated room fan level | Numeric level for charts and triggers | `0`–`5` |

For comparisons with raw board codes such as `6`, `110` or `132`, use the
`num_val` attribute. For example, with Spanish entity IDs,
`{{ state_attr('sensor.salon_pellets_ventilador_ambiente_estimado', 'num_val') }}`
returns the original output. Adapt the IDs in the
[example fan automation](examples/ventilador_salon.yaml) to your device.

The integration reads `30009` directly when the normal snapshot omits it.
Changing only AIR from Auto to 5 changed `20575` from 6 to 5 while `20364`
remained 6. With the stove off, the output stayed at 0. The output unit is
unconfirmed on this board. The estimated level uses the following observations.

| `30009` | 0 | 112 | 132 | 153 | 171 | 190 |
| --- | --- | --- | --- | --- | --- | --- |
| Estimated room fan level | 0 | 1 | 2 | 3 | 4 | 5 |

Unrecognized outputs show an unknown state on **Estimated room fan level** with
the raw value in `num_val`. Room fan level and combustion power can differ during
transitions. On the observed stove, `30011` returned 120 during checks, 0
during stabilization, 9 during modulation, 7 during shutdown or standby and
110 in OFF, Block and some transitions. **Current combustion power** shows
zero only when `30001` explicitly reports OFF. During startup, modulation,
shutdown, standby or a block, the level is unknown. These gaps keep phase
codes out of the power chart. Check **State** for the phase and `num_val`
for the original board reading.

`20364`, `20575`, and `20614` are reported with the writable marker `B`.
Use the dedicated controls on the four-button profile. The generic
`4heat.set_value` action still accepts writable raw sensors on the generic
profile. It cannot change recipes.

### Error reset

On the four-button profile, **Reset error** is available while the board
reports an active error. After correcting the cause and following the
manufacturer's guidance, **one press** requests a reset. The integration
rereads the fault and sends `30255` only if the same error is still active.
The next reading determines whether it cleared. Changing a setting never
sends a reset or a start command.

The generic profile retains its **Error** switch. Turning it off requests a
reset and turning it on only refreshes its state. Neither action resets the
maintenance counter.

### Registers still under investigation

On the four-button profile these six raw sensors are hidden by default under Diagnostics.
None changed when AIR was switched from Auto to 5. The profile prevents
writes to all six, including those that carry the module's `B` marker.

| Register | Observed value | Marker | Evidence |
| --- | --- | --- | --- |
| `20369` | 5 | B | Repeated three times in the snapshot. Its role is unknown. |
| `20570` | 1 | B | Unchanged across the AIR change. |
| `30046`, `30139` | 0 | J | No confirmed meaning or unit. |
| `30142`, `30143` | 10, 40 | J | Repeated together. Insufficient evidence to use them as thermostat limits. |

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
full poll. Also compare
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


