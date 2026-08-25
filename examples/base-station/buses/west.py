# The three nets that have to go round the gateway, drawn as one set of lanes.
#
# WHY THEY ARE HERE TOGETHER. The gateway's east pin row is a wall - pins
# 2.54 mm apart, halos wider than half of that, no gap on either layer - so
# anything leaving its WEST row has to go round the whole module. Exactly three
# nets do: the two LED cathodes and SETUP_N. Routed one at a time, the first
# takes the best lane and the others find the margin full; routed as three
# lanes, each has its own.
#
# Out of the pin westward, down the left margin, east along the bottom, and up
# to the target. The lane order is what keeps them apart:
#
#   SETUP_N   innermost, climbs first (its target is furthest west)
#   RADIO     middle
#   WIFI      outermost, climbs last (its target is furthest east)
#
# The one that climbs first has to be the inner lane, so the ones still running
# east pass beneath its climb rather than through it.
LAYER = "F.Cu"

NETS = {
    "SETUP_N": [
        (114.280, 154.460), (113.400, 154.460), (112.500, 155.360),
        (112.500, 166.600), (113.400, 167.500), (145.100, 167.500),
        (146.000, 166.600), (146.000, 152.800), (144.625, 151.425),
        (144.625, 150.000), (142.825, 150.000),
    ],
    "RADIO_LED_K": [
        (114.280, 151.920), (112.960, 151.920), (111.300, 153.580),
        (111.300, 167.700), (112.960, 169.360), (157.340, 169.360),
        (159.000, 167.700), (159.000, 158.400), (155.538, 158.400),
        (153.938, 160.000),
    ],
    "WIFI_LED_K": [
        (114.280, 149.380), (112.400, 149.380), (110.100, 151.680),
        (110.100, 168.900), (111.800, 170.600), (159.300, 170.600),
        (161.000, 168.900), (161.000, 151.487), (155.300, 151.487),
        (153.787, 153.000),
    ],
}
