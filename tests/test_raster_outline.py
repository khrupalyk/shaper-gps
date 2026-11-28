"""Geometry contract checks for the optional image-to-contour research path."""
import math
import pytest

pytest.importorskip('cv2')
pytest.importorskip('shapely')
from PIL import Image, ImageDraw
from shaper.raster_outline import extract_outline


def image_with(*rectangles):
    image = Image.new('RGB',(128,128),'white')
    draw = ImageDraw.Draw(image)
    for rectangle in rectangles:
        draw.rectangle(rectangle,fill='black')
    return image


def test_outer_outline_discards_holes_and_obeys_coordinate_contract():
    image = image_with((25,35,100,95))
    ImageDraw.Draw(image).rectangle((45,55,80,75),fill='white')
    for count in (3,128,1024):
        points,fraction = extract_outline(image,points=count,median_pixels=3,simplify_pixels=.75)
        assert len(points)==count and points[0]!=points[-1]
        assert fraction == 1
        assert all(math.isfinite(v) and -1<=v<=1 for point in points for v in point)
        for axis in (0,1):
            values=[point[axis] for point in points]
            assert min(values)+max(values)==pytest.approx(0)


def test_disconnected_objects_are_not_silently_combined():
    with pytest.raises(ValueError,match='disconnected'):
        extract_outline(image_with((20,30,45,95),(75,30,105,95)),median_pixels=3,simplify_pixels=.75)


def test_cropped_and_blank_images_are_rejected():
    with pytest.raises(ValueError,match='border'):
        extract_outline(image_with((0,20,90,100)))
    with pytest.raises(ValueError,match='Empty'):
        extract_outline(image_with())
