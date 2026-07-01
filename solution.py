"""
Ride assignment solver.

Picks which driver gets which ride so that premium drivers handle as
much fare value as possible, while respecting that drivers need time
to travel between dropoffs and next pickups.
"""

import json
import math
from datetime import datetime, timedelta

# Speed assumption - 30 km/h feels about right for city driving.
# This is a big simplification but works for the test data.
AVG_SPEED_KMPH = 30.0
TIME_FMT = "%H:%M"


# ---------------------------------------------------------------
# Geometry helpers - approximate distances using lat/lon
# ---------------------------------------------------------------

def haversine_km(p1, p2):
    """Distance in km between two (lat, lon) points."""
    R = 6371.0
    lat1, lon1 = math.radians(p1[0]), math.radians(p1[1])
    lat2, lon2 = math.radians(p2[0]), math.radians(p2[1])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def travel_minutes(dist_km):
    """Convert km to minutes at assumed speed."""
    return (dist_km / AVG_SPEED_KMPH) * 60.0


# ---------------------------------------------------------------
# Data wrappers
# ---------------------------------------------------------------

class Ride:
    def __init__(self, raw):
        self.id = raw["ride_id"]
        self.pickup = raw["pickup_location"]
        self.dropoff = raw["dropoff_location"]
        self.price = float(raw["price"])
        self.pickup_time = datetime.strptime(raw["pickup_time"], TIME_FMT)
        # We don't get ride duration in the data, so estimate from distance.
        ride_km = haversine_km(self.pickup, self.dropoff)
        self.duration_min = travel_minutes(ride_km)
        self.dropoff_time = self.pickup_time + timedelta(minutes=self.duration_min)

    def __repr__(self):
        return f"Ride({self.id}, {self.pickup_time.strftime(TIME_FMT)})"


class Driver:
    def __init__(self, raw):
        self.id = raw["driver_id"]
        self.is_premium = bool(raw["is_premium"])
        self.rides = []  # list of Ride objects, kept in pickup order

    @property
    def last_ride(self):
        return self.rides[-1] if self.rides else None

    @property
    def total_price(self):
        return sum(r.price for r in self.rides)

    @property
    def total_wait_minutes(self):
        """Cumulative idle time between consecutive rides."""
        total = 0.0
        for i in range(1, len(self.rides)):
            prev = self.rides[i - 1]
            curr = self.rides[i]
            reposition = travel_minutes(haversine_km(prev.dropoff, curr.pickup))
            earliest = prev.dropoff_time + timedelta(minutes=reposition)
            total += (curr.pickup_time - earliest).total_seconds() / 60.0
        return total


# ---------------------------------------------------------------
# Feasibility check
# ---------------------------------------------------------------

def wait_if_appended(prev_ride, next_ride):
    """
    How many minutes would the driver wait between finishing prev_ride
    and starting next_ride (including travel time between them)?
    Returns None if it's not possible (would overlap).
    """
    if prev_ride is None:
        # No prior commitment, driver is free.
        return 0.0
    reposition_km = haversine_km(prev_ride.dropoff, next_ride.pickup)
    reposition_min = travel_minutes(reposition_km)
    earliest_arrival = prev_ride.dropoff_time + timedelta(minutes=reposition_min)
    if earliest_arrival > next_ride.pickup_time:
        return None  # can't make it
    return (next_ride.pickup_time - earliest_arrival).total_seconds() / 60.0


# ---------------------------------------------------------------
# Assignment logic
# ---------------------------------------------------------------

def assign_rides(rides, drivers):
    """
    Greedy assignment loop.

    We sort rides by time and hand them out one by one. For each ride:
      - First check premium drivers. If any can take it, pick the
        one with the best combined score (wait time + load penalty).
      - If no premium driver can take it, try regular drivers.
      - If no one can take it, it stays unassigned.

    The load penalty (alpha) stops the same driver from hoarding
    rides just because they happened to be closest for the first one.
    """
    rides_sorted = sorted(rides, key=lambda r: r.pickup_time)
    premium_drivers = [d for d in drivers if d.is_premium]
    regular_drivers = [d for d in drivers if not d.is_premium]

    unassigned = []
    alpha = 1.0  # how much to penalize drivers who already have many rides

    for ride in rides_sorted:
        chosen = None

        # Try premium first, then regular.
        for pool in (premium_drivers, regular_drivers):
            best_driver = None
            best_score = None
            for d in pool:
                w = wait_if_appended(d.last_ride, ride)
                if w is None:
                    continue
                # Lower score = better. Penalize drivers with
                # lots of rides to keep things fair.
                score = w + alpha * len(d.rides)
                if best_score is None or score < best_score:
                    best_driver = d
                    best_score = score
            if best_driver is not None:
                chosen = best_driver
                break

        if chosen is None:
            unassigned.append(ride)
            continue

        chosen.rides.append(ride)

    return unassigned


# ---------------------------------------------------------------
# Post-hoc validation - double check no overlaps
# ---------------------------------------------------------------

def validate_schedule(drivers):
    """Sanity check: make sure no driver has conflicting rides."""
    errors = []
    for d in drivers:
        if len(d.rides) < 2:
            continue
        d.rides.sort(key=lambda r: r.pickup_time)
        for i in range(len(d.rides) - 1):
            prev = d.rides[i]
            curr = d.rides[i + 1]
            reposition = travel_minutes(haversine_km(prev.dropoff, curr.pickup))
            earliest = prev.dropoff_time + timedelta(minutes=reposition)
            if earliest > curr.pickup_time:
                overlap = (earliest - curr.pickup_time).total_seconds() / 60.0
                errors.append(
                    f"Driver {d.id}: Ride {prev.id} -> Ride {curr.id} "
                    f"overlaps by {overlap:.1f}min"
                )
    return errors


# ---------------------------------------------------------------
# Output
# ---------------------------------------------------------------

def print_output(drivers):
    blocks = []
    for d in drivers:
        d.rides.sort(key=lambda r: r.pickup_time)
        lines = [
            f"Driver: {d.id} (Premium: {d.is_premium})",
            f"Total Price: {d.total_price:.2f}",
            "Rides:",
        ]
        for r in d.rides:
            lines.append(f"  {r.id}: {r.pickup_time.strftime(TIME_FMT)}")
        blocks.append("\n".join(lines))
    print(("\n" + "-" * 3 + "\n").join(blocks))


def print_stats(drivers):
    """Show how the assignment is distributed across drivers."""
    premium = [d for d in drivers if d.is_premium]
    regular = [d for d in drivers if not d.is_premium]

    prem_rides = sum(len(d.rides) for d in premium)
    reg_rides = sum(len(d.rides) for d in regular)
    prem_rev = sum(d.total_price for d in premium)
    reg_rev = sum(d.total_price for d in regular)
    total_rev = prem_rev + reg_rev

    print("\n" + "=" * 50)
    print("UTILIZATION STATISTICS")
    print("=" * 50)
    print(f"Premium drivers: {len(premium)} total, {sum(1 for d in premium if d.rides)} with rides")
    print(f"Regular drivers: {len(regular)} total, {sum(1 for d in regular if d.rides)} with rides")
    print(f"Total rides:      {prem_rides + reg_rides}")
    print(f"  Premium:        {prem_rides} ({prem_rides/(prem_rides+reg_rides)*100:.0f}%)")
    print(f"  Regular:        {reg_rides} ({reg_rides/(prem_rides+reg_rides)*100:.0f}%)")
    print(f"Total revenue:    ${total_rev:.2f}")
    print(f"  Premium:        ${prem_rev:.2f} ({prem_rev/total_rev*100:.0f}%)")
    print(f"  Regular:        ${reg_rev:.2f} ({reg_rev/total_rev*100:.0f}%)")

    print(f"\nBreakdown (premium drivers, by ride count):")
    for d in sorted(premium, key=lambda x: -len(x.rides)):
        avg_wait = d.total_wait_minutes / max(len(d.rides) - 1, 1)
        print(f"  Driver {d.id:>2}: {len(d.rides):>2} rides, "
              f"${d.total_price:>6.2f}, avg_wait {avg_wait:.1f}min")

    if reg_rides > 0:
        print(f"\nBreakdown (regular drivers, by ride count):")
        for d in sorted(regular, key=lambda x: -len(x.rides)):
            if d.rides:
                print(f"  Driver {d.id:>2}: {len(d.rides):>2} rides, ${d.total_price:>6.2f}")


def main():
    with open("rides.json") as f:
        rides = [Ride(r) for r in json.load(f)]
    with open("drivers.json") as f:
        drivers = [Driver(d) for d in json.load(f)]

    unassigned = assign_rides(rides, drivers)

    # Check for schedule conflicts before printing.
    errors = validate_schedule(drivers)
    if errors:
        print("SCHEDULE ERRORS:")
        for e in errors:
            print(f"  {e}")
    else:
        print("Schedule check passed - no overlaps.\n")

    print_output(drivers)

    premium_total = sum(d.total_price for d in drivers if d.is_premium)
    print("\n" + "=" * 40)
    print(f"Total price earned by PREMIUM drivers: ${premium_total:.2f}")
    if unassigned:
        print(f"WARNING: {len(unassigned)} ride(s) could not be assigned: "
              f"{[r.id for r in unassigned]}")
    else:
        print("All rides successfully assigned.")

    print_stats(drivers)


if __name__ == "__main__":
    main()
