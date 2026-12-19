// Keep the plate centered in XY with its bottom face at Z = 0 mm.
right_x = 20;
difference() {
    translate([-30, -20, 0]) cube([60, 40, 6]);
    for (x = [-20, right_x])
        translate([x, 0, -1]) cylinder(d = 5, h = 8, $fn = 64);
}
