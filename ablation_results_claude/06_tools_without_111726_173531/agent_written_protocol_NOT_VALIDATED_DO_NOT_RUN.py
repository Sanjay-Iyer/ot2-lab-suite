from opentrons import protocol_api

metadata = {'apiLevel': '2.13'}

def run(protocol: protocol_api.ProtocolContext):
    tiprack = protocol.load_labware('opentrons_96_tiprack_20ul', 9)
    pipette = protocol.load_instrument('p20_single_gen2', 'left', tip_racks=[tiprack])
    plate = protocol.load_labware('corning_96_wellplate_340ul_flat', 4)
    vials = protocol.load_labware('opentrons_24_tuberack_generic_2ml_screwcap', 7)
    paper = protocol.load_labware('corning_96_wellplate_340ul_flat', 5)

    # Dilutions
    # 2x: 75uL stock, 75uL water
    # 4x: 37.5uL stock, 112.5uL water
    # 8x: 18.75uL stock, 131.25uL water
    
    # Printing
    # 5uL from A11 to A1, B11 to B1, C11 to C1
    pass
