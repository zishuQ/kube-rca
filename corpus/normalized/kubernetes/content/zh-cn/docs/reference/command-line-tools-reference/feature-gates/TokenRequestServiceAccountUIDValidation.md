此特性门控用于确保 TokenRequest 中提供的 UID 与正在请求令牌的 ServiceAccount UID 一致。  
此特性门控有助于防止滥用 TokenRequest API，确保令牌只会签发给正确的 ServiceAccount。
