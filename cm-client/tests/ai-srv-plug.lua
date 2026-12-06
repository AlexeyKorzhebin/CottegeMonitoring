-- Share the exact offline behavior checks used by the guarded resident deploy.
arg = { (arg and arg[1]) or 'cm-client/scripts/mqtt_listen.lua', 'check' }
dofile('deploy/resident-harness.lua')
