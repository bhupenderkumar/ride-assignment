"""
Ride Assignment Solution
=========================
Assigns a static set of rides to a static set of drivers such that:
  - every ride is assigned to exactly one driver
  - no driver has time-overlapping rides (accounting for travel time
    between the dropoff of one ride and the pickup of the next)
  - total price earned by PREMIUM drivers is maximized
  - (secondary) no ride is left unassigned
  - (secondary) waiting time between consecutive rides for a driver is minimized

Improvements over v1:
  - Load-balanced driver selection (prevents one driver from being
    over-allocated while others sit idle)
  - Post-hoc schedule validation (verifies no overlaps)
  - Detailed output statistics (utilization, avg wait, load distribution)
"""

import json
import math
from datetime import datetime, timedelta

AVG_SPEED_KMPH = 30.0
TIME_FMT = "%H:%M"


def haversine_km(p1, p2):
    """Great-circle distance in km between two [lat, lon] pairs."""
    R = 6371.0
    lat1, lon1 = math.radians(p1[0]), math.radians(p1[1])
    lat2, lon2 = math.radians(p2[0]), math.radians(p2[1])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def travel_minutes(dist_km):
    return (dist_km / AVG_SPEED_KMPH) * 60.0


class Ride:
    def __init__(self, raw):
        self.id = raw["ride_id"]
        self.pickup = raw["pickup_location"]
        self.dropoff = raw["dropoff_location"]
        self.price = float(raw["price"])
        self.pickup_time = datetime.strptime(raw["pickup_time"], TIME_FMT)
        self.duration_min = travel_minutes(haversine_km(self.pickup, self.dropoff))
        self.dropoff_time = self.pickup_time + timedelta(minutes=self.duration_min)

    def __repr__(self):
        return f"Ride({self.id}, {self.pickup_time.strftime(TIME_FMT)})"


class Driver:
    def __init__(self, raw):
        self.id = raw["driver_id"]
        self.is_premium = bool(raw["is_premium"])
        self.schedule = []

    @property
    def last_ride(self):
        return self.schedule[-1] if self.schedule else None

    @property
    def total_price(self):
        return sum(r.price for r in self.schedule)

    @property
    def total_wait_minutes(self):
        total = 0.0
        for i in range(1, len(self.schedule)):
            prev = self.schedule[i - 1]
            curr = self.schedule[i]
            reposition = travel_minutes(haversine_km(prev.dropoff, curr.pickup))
            earliest = prev.dropoff_time + timedelta(minutes=reposition)
            total += (curr.pickup_time - earliest).total_seconds() / 60.0
        return total


def wait_minutes_if_appended(prev_ride, next_ride):
    """Minutes idle between prev_ride finish and next_ride start.
    Returns None if infeasible (cannot reach in time)."""
    if prev_ride is None:
        return 0.0
    reposition_min = travel_minutes(haversine_km(prev_ride.dropoff, next_ride.pickup))
    earliest_arrival = prev_ride.dropoff_time + timedelta(minutes=reposition_min)
    if earliest_arrival > next_ride.pickup_time:
        return None
    return (next_ride.pickup_time - earliest_arrival).total_seconds() / 60.0


def driver_score(wait_minutes, driver, alpha=1.0):
    """Composite score for choosing which driver gets a ride.
    Lower is better. Balances wait time (primary) with current
    load (secondary) to prevent one driver from getting overloaded.
    alpha=0 -> pure min-wait (original behavior).
    alpha=0.3 -> moderate load balancing.
    """
    if alpha == 0:
        return wait_minutes
    load_penalty = len(driver.schedule) * alpha
    return wait_minutes + load_penalty


def assign_rides(rides, drivers):
    """
    Greedy, premium-priority, load-balanced driver assignment.

    Rides are processed in ascending pickup_time order. For each ride:
      1. Search premium drivers for all feasible assignments.
      2. Score each by composite (wait + load_penalty), pick the best.
      3. If no premium driver is feasible, fall back to regular drivers.
      4. If no driver at all is feasible, mark as unassigned.
    """
    rides_sorted = sorted(rides, key=lambda r: r.pickup_time)
    premium = [d for d in drivers if d.is_premium]
    regular = [d for d in drivers if not d.is_premium]

    unassigned = []

    for ride in rides_sorted:
        chosen = None

        for pool in (premium, regular):
            best, best_score = None, None
            for d in pool:
                w = wait_minutes_if_appended(d.last_ride, ride)
                if w is None:
                    continue
                score = driver_score(w, d)
                if best is None or score < best_score:
                    best, best_score = d, score
            if best is not None:
                chosen = best
                break

        if chosen is None:
            unassigned.append(ride)
            continue

        chosen.schedule.append(ride)

    return unassigned


def validate_schedule(drivers):
    """Post-hoc validation: verify no driver has overlapping rides."""
    errors = []
    for d in drivers:
        if len(d.schedule) < 2:
            continue
        d.schedule.sort(key=lambda r: r.pickup_time)
        for i in range(len(d.schedule) - 1):
            prev = d.schedule[i]
            curr = d.schedule[i + 1]
            reposition = travel_minutes(haversine_km(prev.dropoff, curr.pickup))
            earliest_arrival = prev.dropoff_time + timedelta(minutes=reposition)
            if earliest_arrival > curr.pickup_time:
                errors.append(
                    f"Driver {d.id}: Ride {prev.id} (dropoff {prev.dropoff_time.strftime(TIME_FMT)}) "
                    f"-> Ride {curr.id} (pickup {curr.pickup_time.strftime(TIME_FMT)}) "
                    f"overlap by {(earliest_arrival - curr.pickup_time).total_seconds() / 60.0:.1f}min"
                )
    return errors


def print_output(drivers):
    blocks = []
    for d in drivers:
        d.schedule.sort(key=lambda r: r.pickup_time)
        lines = [
            f"Driver: {d.id} (Premium: {d.is_premium})",
            f"Total Price: {d.total_price:.2f}",
            "Rides:",
        ]
        for r in d.schedule:
            lines.append(f"  {r.id}: {r.pickup_time.strftime(TIME_FMT)}")
        blocks.append("\n".join(lines))
    print(("\n" + "-" * 3 + "\n").join(blocks))


def print_stats(drivers):
    premium = [d for d in drivers if d.is_premium]
    regular = [d for d in drivers if not d.is_premium]

    premium_rides = sum(len(d.schedule) for d in premium)
    regular_rides = sum(len(d.schedule) for d in regular)
    premium_revenue = sum(d.total_price for d in premium)
    regular_revenue = sum(d.total_price for d in regular)
    total_revenue = premium_revenue + regular_revenue

    print("\n" + "=" * 50)
    print("UTILIZATION STATISTICS")
    print("=" * 50)
    print(f"Premium drivers: {len(premium)} active, "
          f"{sum(1 for d in premium if d.schedule)} with rides")
    print(f"Regular drivers: {len(regular)} active, "
          f"{sum(1 for d in regular if d.schedule)} with rides")
    print(f"Total rides:      {premium_rides + regular_rides}")
    print(f"  Premium:        {premium_rides} ({premium_rides/(premium_rides+regular_rides)*100:.0f}%)")
    print(f"  Regular:        {regular_rides} ({regular_rides/(premium_rides+regular_rides)*100:.0f}%)")
    print(f"Total revenue:    ${total_revenue:.2f}")
    print(f"  Premium:        ${premium_revenue:.2f} ({premium_revenue/total_revenue*100:.0f}%)")
    print(f"  Regular:        ${regular_revenue:.2f} ({regular_revenue/total_revenue*100:.0f}%)")

    print(f"\nLoad distribution (premium drivers):")
    for d in sorted(premium, key=lambda x: -len(x.schedule)):
        avg_wait = d.total_wait_minutes / max(len(d.schedule) - 1, 1)
        print(f"  Driver {d.id:>2}: {len(d.schedule):>2} rides, "
              f"${d.total_price:>6.2f}, avg_wait {avg_wait:.1f}min")

    if regular_rides > 0:
        print(f"\nLoad distribution (regular drivers):")
        for d in sorted(regular, key=lambda x: -len(x.schedule)):
            if d.schedule:
                print(f"  Driver {d.id:>2}: {len(d.schedule):>2} rides, ${d.total_price:>6.2f}")


def main():
    with open("rides.json") as f:
        rides = [Ride(r) for r in json.load(f)]
    with open("drivers.json") as f:
        drivers = [Driver(d) for d in json.load(f)]

    unassigned = assign_rides(rides, drivers)

    errors = validate_schedule(drivers)
    if errors:
        print("SCHEDULE VALIDATION ERRORS:")
        for e in errors:
            print(f"  {e}")
    else:
        print("Schedule validation: ALL CLEAR (no overlaps).\n")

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
