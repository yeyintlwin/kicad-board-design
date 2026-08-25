# V_PROT's dive to the bottom layer, at the TVS.
#
# This piece already existed and was correct. It was lost when Q1's source and
# drain were swapped: ripping V_PROT inside the DC IN block to redraw the two
# millimetres at Q1 also took the via that carries the whole rail down to B.Cu
# and out to the buck, because that via sits inside the same rectangle.
#
# So it is put back exactly where it was, rather than re-searched. Nothing about
# it was wrong, and a fresh search would find a different answer to a question
# that had already been settled - which is how a board loses a routing decision
# nobody meant to reopen.
LAYER = "F.Cu"

NETS = {
    "V_PROT": [
        (132.000, 102.000),                     # D2 pad 1, the TVS cathode
        (132.100, 102.100),
        (132.100, 103.300),
        (132.100, 103.300, "B.Cu"),             # the via, and the run below it
        (132.100, 103.400, "B.Cu"),
    ],
}
