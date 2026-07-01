# Ride Assignment

Technical challenge solution for assigning rides to drivers, maximizing premium driver revenue.

## Problem

Given a static set of **rides** (pickup/dropoff coords, time, price) and **drivers** (premium or regular), assign every ride exactly once such that:

- No driver has overlapping rides (accounting for travel time)
- **Maximize** total price earned by premium drivers
- Minimize waiting time between rides (secondary)
- Leave no ride unassigned (secondary)

## Algorithm

**Greedy, premium-priority, load-balanced assignment:**

1. Compute ride duration & dropoff time from haversine distance / 30 km/h
2. Sort rides by pickup time ascending
3. For each ride, check premium drivers first for feasible assignment (driver can reach pickup after previous dropoff)
4. Among feasible drivers, pick the one with lowest composite score: `wait_minutes + 1.0 * schedule_length` (balances wait time vs load)
5. Fall back to regular drivers only if no premium driver is available

## Files

| File | Description |
|---|---|
| `solution.py` | Main implementation |
| `rides.json` | Input: 50 NYC rides |
| `drivers.json` | Input: 20 drivers (6 premium) |
| `output_real.txt` | Sample output |
| `SOLUTION_WRITEUP.md` | Detailed design doc |

## How to Run

```bash
python3 solution.py
```

Requires Python 3.8+. No external dependencies (uses only stdlib: `json`, `math`, `datetime`).

### Expected Output (on the provided dataset)

- All 50 rides assigned to premium drivers
- Total premium revenue: **$1,727.97**
- No unassigned rides
- Load distribution: 11–14 rides per active premium driver

## GitHub

https://github.com/bhupenderkumar/ride-assignment
