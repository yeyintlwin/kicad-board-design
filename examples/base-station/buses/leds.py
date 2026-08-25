# The two LED cathodes, drawn by hand along the outside of the board.
#
# WHY ROUND THE OUTSIDE. The gateway's east pin row is a wall: pins 2.54 mm
# apart, each pad's clearance halo wider than half of that, so the halos merge
# and nothing crosses that row on either layer. A cathode leaving the WEST row
# has to go round the whole module. The router found paths through the middle,
# but they wandered; the outside is shorter to describe, easier to read, and
# leaves the middle of the board for the nets that need it.
#
# Out of the pin westward, down the left margin, east along the bottom margin,
# up the right of the indicators, and into the LED from the NORTH - the only
# free face it has, since its own anode pad is 1.6 mm to the east.
#
# WIFI is the outer lane and climbs furthest east; RADIO is the inner lane and
# climbs first. That order is what keeps them from crossing: the inner lane's
# climb never reaches the outer lane's run, and the outer lane's climb is east
# of where the inner one has already left.
LAYER = "F.Cu"

NETS = {
    "WIFI_LED_K": [
        (114.280, 149.380), (112.380, 149.380), (110.500, 151.260),
        (110.500, 168.120), (112.380, 170.000), (159.120, 170.000),
        (161.000, 168.120), (161.000, 151.487), (150.700, 151.487),
        (152.213, 153.000),
    ],
    "RADIO_LED_K": [
        (114.280, 151.920), (113.400, 151.920), (112.000, 153.320),
        (112.000, 167.100), (113.400, 168.500), (157.600, 168.500),
        (159.000, 167.100), (159.000, 158.400), (150.462, 158.400),
        (152.062, 160.000),
    ],
}
