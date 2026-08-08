Application containers (or app containers) are the  in a  that are started after any  have completed.

An init container lets you separate initialization details that are important for the overall 
, and that don't need to keep running
once the application container has started.
If a pod doesn't have any init containers configured, all the containers in that pod are app containers.
