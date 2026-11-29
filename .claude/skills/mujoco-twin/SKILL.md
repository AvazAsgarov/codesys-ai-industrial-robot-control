---
name: mujoco-twin
description: Use when building or changing the MuJoCo digital twin of the cell (MJCF robot, conveyor, parts, suction gripper, photo-eyes, bins, cameras), its sensors and actuators, scenario configs, or its synchronisation with the PLC through the OPC UA bridge.
---

# MuJoCo twin (this project)

Design: spec §8, §4.2; ADR 0002.

## Conventions

- SI units everywhere (m, kg, s, rad). Z up. World origin at the robot base.
- The MJCF is generated from the PLC geometry by `src/airc/twin/scene.py` (`build_mjcf`); names are
  short and lower case (`belt`, `cup`, `tcp`, `link1`); cameras `cam_inspect` and `cam_showcase`.
- Joint servos are position actuators with explicit `kp`, damping, armature, `forcerange`
  (torque limit) and gear. Never teleport joints.
- Suction gripper: an equality (weld) constraint, active only when vacuum is on and a ray down from
  the cup finds a part top within 5 mm.
- Photo-eyes: rays across the belt. Bins: a part counts when it rests inside the bin; full at the
  configured capacity. All are booleans to the PLC.
- Belt: parts lying on it are moved by the change of the PLC conveyor position.
- Physics step 2 ms; the inspection camera (25° tilt at PE1) is rendered offscreen once per capture;
  a showcase camera for the viewer and the demo video.

## Sync rules

- The PLC is master of setpoints; the twin is master of physical state and measured joint values.
- Exchange every 20 ms through the bridge; never block the physics loop on I/O.
- Scenario YAML (`config/scenarios/`) fixes seed, spawn rate, part mix, defect rate and injected faults.

Extended in phase P2.
