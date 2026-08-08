The process of safely evicting  from a  to prepare it for maintenance or removal from a .

The `kubectl drain` command is used to mark a  as going out of service. 
When executed, it evicts all  from the . 
If an eviction request is temporarily rejected, `kubectl drain` retries until all  are terminated or a configurable timeout is reached.
