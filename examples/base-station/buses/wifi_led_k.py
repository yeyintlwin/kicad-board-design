# WIFI_LED_K, the gateway's WiFi indicator cathode, drawn by hand on F.Cu.
#
# The search could not find this one and it was right not to: the gateway's east
# pin row is a WALL. Its pins are 2.54 mm apart and each pad's clearance halo is
# wider than half that, so the halos merge and there is no gap between them on
# either layer. Nothing crosses that row. The channel between the two pin rows
# has exactly two ways out - north over the module, which the gateway's own +5V
# rail has, and south under it, which is empty.
#
# So: east into the channel, south down a free column, out under the module,
# east along the empty strip below everything, and up into the LED from the west.
LAYER = "F.Cu"

NETS = {
    "WIFI_LED_K": [
        (114.280, 149.380), (112.500, 149.380), (111.000, 150.880),
        (111.000, 167.000), (113.000, 169.000), (147.780, 169.000),
        (150.000, 166.780), (150.000, 155.213), (152.213, 153.000),
    ],
}
