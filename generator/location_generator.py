"""
Location Information Generator - Generates realistic OTN device location strings.
Simulates real equipment position information including subrack, slot, board, port, and layer/channel.
"""

import random
from typing import Dict, List, Tuple


# Board card types (common OTN line/processing units)
BOARD_TYPES = [
    "K1UNQ2", "K1QN2", "K1SL16", "K1SL64",
    "K1EL4", "K1EL16", "TNG1SL16", "TNG1SL64",
    "TNG2SLO1", "TNG3SLO1", "TNK2SLO1", "TNK3SLO1",
    "K1OB1", "K1OB2", "K1OP1", "K1OP2"
]

# Port types
PORT_TYPES = ["IN", "OUT", "IN1", "OUT1", "IN2", "OUT2", "LINE", "CLIENT"]

# OTN layer types with channel number ranges
LAYER_TYPES = [
    ("OCh", 1, 40),    # Optical Channel
    ("ODU0", 1, 80),
    ("ODU1", 1, 40),
    ("ODU2", 1, 20),
    ("ODU2e", 1, 20),
    ("ODU3", 1, 10),
    ("ODU4", 1, 4),
    ("OTU1", 1, 40),
    ("OTU2", 1, 20),
    ("OTU3", 1, 10),
    ("OTU4", 1, 4),
]

# Alarm type to layer mapping (for more realistic locations)
ALARM_LAYER_MAPPING = {
    "LOS": ["OCh", "OTU1", "OTU2", "OTU3", "OTU4"],
    "ODU": ["ODU0", "ODU1", "ODU2", "ODU2e", "ODU3", "ODU4"],
    "OTS": ["OCh"],
    "OMS": ["OCh"],
}


class LocationGenerator:
    """
    Generates realistic OTN device location strings.
    Format example: 0-subrack-12-K1UNQ2-1(IN1/OUT1)-OCh:1-ODU2:1
    """

    def __init__(self, seed: int = 42):
        """
        Initialize the location generator.

        Args:
            seed: Random seed for reproducibility
        """
        self.seed = seed

    def generate_location(self, node_id: str, alarm_type: str = None) -> str:
        """
        Generate a realistic location string for an alarm.

        Args:
            node_id: Network element ID (e.g., "NE1", "NE3")
            alarm_type: Optional alarm type for more realistic layer selection

        Returns:
            Location string in format: subrack-subrack_num-slot-board-port-layers
        """
        # Extract node number from NE1, NE2, etc.
        node_num = self._extract_node_num(node_id)

        # Subrack: usually 0 or 1 for small devices, more for larger devices
        subrack_num = random.randint(0, min(2, node_num // 3))

        # Slot number: typically 1-16 or 1-20 depending on shelf
        slot_num = random.randint(1, 16)

        # Board type
        board_type = random.choice(BOARD_TYPES)

        # Port
        port_type = random.choice(PORT_TYPES)
        port_num = random.randint(1, 4)

        # Build port part
        if "/" in port_type:
            port_part = f"{port_num}({port_type})"
        else:
            port_part = f"{port_num}({port_type}{port_num}/{port_type}{port_num+1})"

        # Layers - generate 1-2 layers based on alarm type
        layers = self._generate_layers(alarm_type)

        # Combine all parts
        location_parts = [
            f"{subrack_num}-subrack",
            f"{slot_num}",
            f"{board_type}",
            port_part
        ] + layers

        return "-".join(location_parts)

    def _extract_node_num(self, node_id: str) -> int:
        """Extract numeric part from node ID like 'NE1' -> 1."""
        import re
        match = re.search(r'\d+', node_id)
        return int(match.group()) if match else 1

    def _generate_layers(self, alarm_type: str = None) -> List[str]:
        """
        Generate layer/channel information.

        Args:
            alarm_type: Optional alarm type hint

        Returns:
            List of layer strings like ["OCh:1", "ODU2:1"]
        """
        # Determine possible layers based on alarm type
        possible_layers = None
        if alarm_type:
            for key, layers in ALARM_LAYER_MAPPING.items():
                if key in alarm_type:
                    possible_layers = layers
                    break

        if possible_layers is None:
            # Default: pick from any layer
            possible_layers = [lt[0] for lt in LAYER_TYPES]

        # Generate 1-2 layers
        num_layers = random.randint(1, 2)
        layers = []

        for _ in range(num_layers):
            layer_type = random.choice(possible_layers)
            # Find the layer type's range
            channel_range = (1, 20)
            for lt, min_ch, max_ch in LAYER_TYPES:
                if lt == layer_type:
                    channel_range = (min_ch, max_ch)
                    break
            channel = random.randint(channel_range[0], channel_range[1])
            layers.append(f"{layer_type}:{channel}")

        return layers


if __name__ == "__main__":
    # Test location generator
    print("Testing LocationGenerator")
    print("=" * 50)

    loc_gen = LocationGenerator()

    test_nodes = ["NE1", "NE3", "NE5", "NE10", "NE15"]
    test_alarms = [
        "OTS_LOS", "ODU_SNCP_STA_INDI", "MUT_LOS",
        "R_LOS", "OMS_LOS_P", "BEFFEC_EXC"
    ]

    for i, node in enumerate(test_nodes):
        alarm = test_alarms[i % len(test_alarms)]
        location = loc_gen.generate_location(node, alarm)
        print(f"Node: {node:5} | Alarm: {alarm:20} | Location: {location}")
