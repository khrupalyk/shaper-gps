"""Trace a generated monochrome image into one validated outer contour."""
import math
import cv2
import numpy as np
from shaper.curves import validate_polygon
from shaper.geometry import normalize
from shaper.polygon_sampling import TopologyContour


def extract_contour(image, *, simplify_pixels=0., median_pixels=0):
    """Keep the validated full boundary so changing N never needs new inference."""
    if not math.isfinite(simplify_pixels) or not 0 <= simplify_pixels <= 2:
        raise ValueError('Raster simplification must be between zero and two pixels')
    if median_pixels not in (0,3):
        raise ValueError('Median filter must be zero or three pixels')
    gray = cv2.cvtColor(np.asarray(image.convert('RGB')), cv2.COLOR_RGB2GRAY)
    _, mask = cv2.threshold(gray,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    if median_pixels:
        mask = cv2.medianBlur(mask,median_pixels)
    border = np.concatenate((mask[0],mask[-1],mask[:,0],mask[:,-1]))
    if np.mean(border > 0) > .05:
        raise ValueError('Foreground reaches image border; figure may be cropped or background is not white')
    contours,_ = cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    areas = [cv2.contourArea(c) for c in contours]
    if not areas or max(areas) < 16:
        raise ValueError('Empty or negligible silhouette')
    largest = max(range(len(areas)),key=lambda i:areas[i])
    fraction = areas[largest]/sum(areas)
    if fraction < .95:
        raise ValueError('Significant disconnected parts')
    contour = contours[largest]
    if simplify_pixels:
        # Remove subpixel raster stair steps/spurs; validation still rejects crossings.
        contour = cv2.approxPolyDP(contour,simplify_pixels,closed=True)
    vertices = normalize([[float(x),float(-y)] for x,y in contour[:,0,:]])
    validate_polygon(vertices)
    return TopologyContour(vertices), fraction


def extract_outline(image, *, points=256, simplify_pixels=0., median_pixels=0):
    contour, fraction = extract_contour(image, simplify_pixels=simplify_pixels, median_pixels=median_pixels)
    result = contour.sample(points)
    validate_polygon(result)
    return result, fraction
