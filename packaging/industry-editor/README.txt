Run8 Industry Editor - Quick Guide
==================================

Edit Run8 industry configuration files (*.ind) on a map of the track.
Pick track segments, assign them to an industry, and save.


BEFORE YOU START
----------------
- Windows, with Run8 Train Simulator V3 and the routes you want to edit.
- No Python or other software is needed.
- BACK UP the .ind file you are going to edit.


STARTING
--------
1. Unzip the whole folder somewhere you can write to, such as your Desktop or
   Documents. Do not run it from inside the zip, and keep the files together.
2. Double-click  "Edit SoCal.bat"  or  "Edit Southeast.bat".
   Windows may warn that the program is from an unknown publisher, because it
   is not code-signed. Choose "More info", then "Run anyway", if you trust
   where you got it.
3. A black console window opens and then your web browser. Keep the console
   window open while you work; closing it stops the editor.
   If the browser does not open, go to  http://localhost:8010/

The editor runs only on your own computer and is not visible to others.
The first load can take a little while on large regions.

RUN8 INSTALLED SOMEWHERE ELSE?
Open config-socal.ini or config-southeast.ini in Notepad and change the
region_dir line to your region folder. Routes you do not have are shown
greyed out.


THE SCREEN
----------
Left    File buttons, the industry list, and the selected industry's details.
Middle  The track. Neighbouring segments have alternating shades so you can
        see where each begins and ends.
Right   Search, route checkboxes, display options and the colour legend.

Colours:  blue = track      purple = switch      green = in an industry
          orange = in the industry you picked    red = selected


ADDING TRACK TO AN INDUSTRY
---------------------------
1. Check the file name at the top left. Use "Open..." to pick another file.
2. Click an industry in the list, or click "+ Industry" to make a new one.
3. Click track segments to select them (click again to deselect), or hold
   Shift and drag a box. Esc clears the selection.
   To fill a run of track: click the first segment, then Ctrl+click one farther
   along. Everything between is selected. It stops before a switch, because the
   route could diverge there; click past the switch and repeat to carry on.
4. Click  "Add ... selected segments".

   IMPORTANT: selected (red) segments are NOT part of the industry until you
   press Add. Check that they appear under "Track segments".

5. If another industry already uses a segment, choose "Keep both",
   "Move here" or "Cancel".
6. Click "Save" (or press Ctrl+S).
7. Reload the industry configuration in Run8 to see the change.

To remove track: click the X beside it in the table, or select the segments on
the map and click "Remove selected". Clicking one of the current industry's
segments on the map highlights it in the table and scrolls to it.


EDITING AN INDUSTRY
-------------------
- Name, Local symbol, Tag, and "Process cars in blocks".
- Direction: each track entry has a value from 0 to 3. Its meaning is not
  documented here. New entries use 0 unless you change the "direction" box
  beside the Add button; compare with similar existing industries.
- Producer rules: one per car type, with loads or empties, hours, capacity,
  tags and filters. Use "+ Add rule for car type..." to add one. Separate tags
  or filters with commas.
- "Delete industry" removes it from the file (after asking).


FILES
-----
New        Start an empty configuration.
Open...    Open a .ind file.
Save       Write the current file.
Save As... Write to a new name. A safe way to experiment.

When Save replaces a file, the editor keeps:
   <file>.bak    the version from just before this save
   <file>.orig   the version from before the editor first saved over it
To undo, close Run8 and rename the one you want back to the .ind name.

If Save reports that it cannot write the file, Windows may be protecting the
folder. Use "Save As..." to save elsewhere, then copy the file into place.


MAP CONTROLS
------------
Drag                 move the map
Mouse wheel          zoom
Hover over a segment shows its number, length and industries (after a moment)
Search               a section number, or part of an industry name or tag
Track opacity        fade the track
Track thickness      thicker or thinner lines (turn down in tight yards)
Segment hash marks   a tick where each segment meets the next (zoomed in)
Mileposts            show mileposts and named markers
Signals              show signals (Absolute / Intermediate)
Industry tags        labels, shown when zoomed in
Dark mode            dark background


PROBLEMS
--------
- Console shows "Config error" or "No region has a TrackDatabase.r8":
  region_dir in the .ini file does not match your Run8 install.
- "Could not use port 8010": the editor is already running. Close the other
  console window first.
- Page says "Session expired": the editor was restarted. Reload the page.
