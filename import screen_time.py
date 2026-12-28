import screen_time
import usage_log

data = usage_log.day_1

total_time = screen_time.count_minutes(data, [])
print("Total screen time: " + str(total_time) + " minutes")

personal_time = screen_time.count_minutes(data, ["zoom", "khan_academy"])
print("Personal screen time: " + str(personal_time) + " minutes")

num_sessions = screen_time.count_sessions(data)
print("Total screen sessions: " + str(num_sessions))

avg_session = screen_time.get_average_session_length(data)
print("Average session length: " + str(avg_session) + " minutes")
