"""Logical Qt coordinates, including screens with negative origins."""


def clamp_wheel(cursor, screen, size):
    x, y, width, height = screen
    w, h = size
    cx, cy = cursor
    # If a screen is smaller than the wheel, align to its available origin.
    return (max(x, min(round(cx-w/2), x+max(0, width-w))),
            max(y, min(round(cy-h/2), y+max(0, height-h))))
