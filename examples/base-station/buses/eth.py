# The SPI bundle: Ethernet module to gateway, six tracks running together.
#
# THE SHAPE, in three parts.
#
# 1. UNDER THE ETHERNET MODULE the six are brought into the order the gateway
#    needs and lined up on y = 106:
#
#        CS   INT    RST    SCK    MISO   MOSI      west to east
#        148  149.8  151.6  153.4  155.2  157.0
#
#    That order is not a choice. At the gateway each track peels out of the
#    bundle without crossing the ones still in it, which fixes the order at that
#    end - and one layer cannot reorder a bundle. So the reordering is done HERE,
#    between the module's two pin rows, and every hole it costs lands in one
#    place instead of being scattered down the board.
#
# 2. THE RUN. Six parallel 45 degree lines from y = 106 to the gateway. The
#    order is already right, so none of them crosses another.
#
# 3. UNDER THE GATEWAY each drops down its own lane and steps sideways into its
#    pin - west row from the east, east row from the west. The one that peels
#    off first is the outermost, so the ones still in the bundle are never cut.
#
# THE PITCH IS 1.8 mm, and that is arithmetic rather than taste. Two tracks need
# clearance plus half of each width between them, which here is 1.15 mm. On a 45
# degree run the perpendicular gap is the pitch over root two, so a 1.0 mm pitch
# gives 0.71 and was refused; 1.8 gives 1.27.
#
# Socket pins are through-hole, so the copper is already on B.Cu at both ends
# and the only vias are the three crossovers in part 1.
LAYER = "B.Cu"

NETS = {
    # --- to the gateway's WEST row, x = 114.28 -----------------------------
    "ETH_CS": [
        (144.84,  99.56), (146.00,  99.56), (148.00, 101.56),
        (148.00, 101.56, "F.Cu"), (148.00, 104.80, "F.Cu"),   # over ETH_INT
        (148.00, 104.80, "B.Cu"), (148.00, 106.00),
        (117.00, 137.00), (117.00, 157.00), (114.28, 157.00),
    ],
    "ETH_INT": [
        (144.84, 102.10), (146.80, 102.10), (149.80, 105.10), (149.80, 106.00),
        (119.00, 136.80), (119.00, 159.54), (114.28, 159.54),
    ],
    "ETH_RST": [
        (165.16,  99.56), (158.80,  99.56),
        (158.80,  99.56, "F.Cu"), (151.60,  99.56, "F.Cu"),   # over MOSI, SCK
        (151.60,  99.56, "B.Cu"), (151.60, 106.00),
        (121.00, 136.60), (121.00, 162.08), (114.28, 162.08),
    ],
    # --- to the gateway's EAST row, x = 129.72 -----------------------------
    "ETH_SCK": [
        (144.84,  97.02), (151.00,  97.02), (153.40,  99.42), (153.40, 106.00),
        (125.00, 134.40), (125.00, 162.08), (129.72, 162.08),
    ],
    "ETH_MISO": [
        (165.16, 102.10), (158.80, 102.10),
        (158.80, 102.10, "F.Cu"), (155.20, 102.10, "F.Cu"),   # over MOSI
        (155.20, 102.10, "B.Cu"), (155.20, 106.00),
        (126.50, 134.70), (126.50, 159.54), (129.72, 159.54),
    ],
    "ETH_MOSI": [
        (144.84,  94.48), (155.00,  94.48), (157.00,  96.48), (157.00, 106.00),
        (128.00, 135.00), (128.00, 157.00), (129.72, 157.00),
    ],
}
