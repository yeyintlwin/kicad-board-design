# The two indicator anodes, drawn by hand.
#
# With the LEDs turned round the cathode faces east, where its track arrives,
# and the anode faces west - so the anode has to get from the resistor's east
# pad across to the LED's west pad. The router bought that with two vias each.
# It does not need them: south out of the resistor, one 45 degree cut across,
# and down into the pad, passing east of the resistor's supply pad and west of
# the LED's cathode.
LAYER = "F.Cu"

NETS = {
    "WIFI_LED_A": [
        (153.825, 150.000), (153.825, 150.900), (152.213, 152.512),
        (152.213, 153.000),
    ],
    "RADIO_LED_A": [
        (153.825, 157.000), (153.825, 157.900), (152.062, 159.663),
        (152.062, 160.000),
    ],
}
