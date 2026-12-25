"""What does the radar find, and what does it only imagine? Many measurements, because noise is random."""


def share(radar, count, *places):
    """In how many measurements is there a target at all these places? places: (range, speed)"""
    good = 0
    for found in radar.measure(count):
        good += all(any(abs(t.range - r) < 0.8 and abs(t.speed - v) < 1.0 for t in found) for r, v in places)
    return good / count


def test_car_far_away(generator, radar, check):
    generator.scene({"range": 200, "speed": -20, "rcs": 10}, flicker=True)
    check("DET-001", share(radar, 200, (200, -20)))


def test_person(generator, radar, check):
    generator.scene({"range": 80, "speed": 1.5, "rcs": -8}, flicker=True)
    check("DET-002", share(radar, 200, (80, 1.5)))


def test_person_behind_a_truck(generator, radar, check):
    """The strong echo of the truck must not hide the weak echo of the person."""
    generator.scene({"range": 40, "speed": 0, "rcs": 30}, {"range": 46, "speed": 0, "rcs": -5})
    check("DET-003", share(radar, 60, (46, 0)))


def test_two_cars_close_together(generator, radar, check):
    generator.scene({"range": 90, "speed": 10}, {"range": 92, "speed": 10})
    check("RNG-002", share(radar, 60, (90, 10), (92, 10)))


def test_empty_road(generator, radar, check):
    generator.scene()
    check("FAL-001", 100 * sum(len(f) for f in radar.measure(200)) / 200)


def test_no_ghosts_around_a_truck(generator, radar, check):
    """Without this test, a ghost next to the truck could be mistaken for the person in the test above."""
    generator.scene({"range": 40.2, "speed": 5.2, "rcs": 30})
    check("FAL-002", 100 * sum(len(f) - 1 for f in radar.measure(60)) / 60)
