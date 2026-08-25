# V_IN to its test point, along the top edge of the board.
#
# TP1 sits at the far right and V_IN is at the top left, and by the time the
# test points were routed the middle of the board was full - the SPI bundle
# below, GW_5V's own test-point run across. The search spent eight million
# cells and found nothing.
#
# The top margin is empty: the connector row's pads all start at y = 86.9 and
# the board edge is at 80. So it goes over the top of everything and down the
# two-millimetre gap between the Ethernet module and the LDO.
LAYER = "F.Cu"

NETS = {
    "V_IN": [
        (129.863,  84.000), (129.863,  82.400), (130.963,  81.300),
        (175.200,  81.300), (176.300,  82.400), (176.300,  87.000),
        # ONE bridge over two parallel rivers: +3V3 crosses at y = 88.10 and
        # +5V at 99.10, eleven millimetres apart. Two dives would be two slots
        # in the plane and four holes; this is one of each.
        (176.300,  87.000, "B.Cu"), (176.300, 100.200, "B.Cu"),
        (176.300, 100.200, "F.Cu"), (176.300, 128.300),
        (175.600, 129.000),
    ],
}
