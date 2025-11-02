# Block Sandbox

A lightweight, Minecraft-inspired sandbox written in Python and powered by
Pygame. Explore an infinite, procedurally generated world that streams in by
chunk. Walk around, break blocks, place new ones from your hotbar and tune the
render distance to match your machine.

## Getting Started

1. Create and activate a virtual environment (recommended).
2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```
3. Launch the game:

   ```bash
   python game.py
   ```

## Controls

- **W / A / S / D** – Move the player
- **Mouse Left** – Break the highlighted block
- **Mouse Right** – Place the selected hotbar block
- **Number Keys (1-7)** – Select a block type on the hotbar
- **- / +** – Decrease / increase render distance (between 1 and 7 chunks)
- **Esc** – Quit the game

Blocks broken from the world go into your inventory. Placing a block consumes it
from the hotbar. The GUI shows your coordinates, current render distance, FPS
and which block you are targeting.

Enjoy wandering the ever-growing world!
