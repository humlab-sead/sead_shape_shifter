# RTK - Rust Token Killer

**Usage**: Optional token-optimized CLI proxy for shell commands. Shell commands work normally when `rtk` is not installed.

The rule for when to use `rtk`, with examples, is in the "rtk" section of `AGENTS.md`. This file lists extra commands.

## Meta Commands

```bash
rtk gain            # Token savings analytics
rtk gain --history  # Recent command savings history
rtk proxy <cmd>     # Run raw command without filtering
```

## Verification

```bash
rtk --version
rtk gain
which rtk
```
