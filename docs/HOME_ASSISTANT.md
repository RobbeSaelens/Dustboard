# Home Assistant (MQTT)

Dustboard can show your robot in Home Assistant, and let Home Assistant start, pause, stop, send home and
locate it. It does this through an MQTT broker, with Home Assistant's automatic discovery: you do not have to
write any YAML.

## What you need

- Home Assistant with the **MQTT** integration set up. The easiest way is the **Mosquitto broker** add-on, then
  Settings, Devices & services, MQTT.
- The broker's address (for the add-on this is the Home Assistant machine, for example `homeassistant.local`),
  and a username and password. Create a dedicated user for Dustboard in Home Assistant (Settings, People) or in
  the broker.

## Set it up

1. Open Dustboard, go to **Settings**, find **Home Assistant (MQTT)**.
2. Fill in the broker's host name or IP address, the port (1883 normally, 8883 with TLS), the username and the
   password. Leave **Topic prefix** and **Discovery prefix** alone unless you changed them in Home Assistant.
3. Press **Test connection**. It tries the details you typed without saving anything.
4. Tick **Turn the MQTT bridge on** and press **Save**. The status line says "Connected to the broker".
5. In Home Assistant the robot appears by itself as a device (Settings, Devices & services, MQTT).

The password box is write-only: Dustboard never shows the saved password. Leave it empty to keep the one that is
saved. If you change the host, port or username, type the password again (Dustboard will not send the saved
password to a different place).

## What shows up

| Entity | What it is |
| --- | --- |
| Vacuum | Start, pause, stop, return to dock, locate. States: cleaning, docked, paused, idle, returning, error |
| Battery | Percentage |
| Last error | The robot's error text, or "No error" |
| Last clean area | Square metres of the last or current mission |
| Bin present | On when the bin is in the robot |
| Robot online | On when the robot is reachable through the iRobot cloud |

A paused robot shows as **paused** and "start" resumes it. When Dustboard is not running, Home Assistant shows
the entities as unavailable (the broker publishes that for it).

Only those five commands are accepted over MQTT. Cleaning chosen rooms, schedules and anything else that takes
free-form input is not available this way.

## Good to know

- Dustboard keeps the connection to the broker open and reconnects by itself, waiting longer between attempts
  when the broker stays away (up to a minute).
- While the bridge is off, or no host is filled in, Dustboard makes no connection at all.
- Topics and entity ids contain a short code made from your robot's id, never the id itself.
- If you change the topic prefix or the discovery prefix, the entities under the old names stay in Home Assistant
  until you delete the old device there.
- The broker sees everything the bridge sends. Use a broker on your own network, and TLS if it leaves it.

## If it does not work

- **Test connection says "Not authorized"**: wrong username or password.
- **"Could not reach host:port"**: wrong address or port, or the broker is off or blocked by a firewall.
  In Docker, `localhost` is the container itself, use the broker's real address.
- **Connected, but nothing in Home Assistant**: the Discovery prefix must match the one in Home Assistant's MQTT
  integration (default `homeassistant`).
