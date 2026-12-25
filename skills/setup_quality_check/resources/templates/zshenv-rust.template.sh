# One sccache limit for the whole machine, not one per project.
export SCCACHE_CACHE_SIZE="${SCCACHE_CACHE_SIZE:-20G}"
