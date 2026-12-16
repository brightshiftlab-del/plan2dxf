# plan2dxf

Turn a short text file into a DXF floor plan: walls with hatching, doors, windows,
room areas, dimensions, title block and north arrow. Pure Python, no dependencies.

Status: early version (0.1). Check every drawing before you use it.

## Use

    python plan2dxf.py examples/apartment.txt -o apartment.dxf

Open the DXF in AutoCAD or any CAD program that reads DXF R12.

## Input format

    title "My flat"
    wall 200                          # wall thickness, mm
    room NAME x y width depth         # inner rectangle of a room
    door ROOM side offset width       # side: north, south, east, west
    window ROOM side offset width

Leave a gap between neighbouring rooms for the wall between them (e.g. 200).

## Limits

- Rectangular rooms only.
- Dimensions are lines and text, not associative AutoCAD dimensions.
- Doors swing into the named room, hinged at the left or bottom end.

## Tests

    python -m unittest discover tests

## About

Built with AI assistance (Claude).

## Licence

MIT
