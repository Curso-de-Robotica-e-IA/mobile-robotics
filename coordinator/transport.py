"""ROS 2 adapter. Import ROS only when the live transport is selected."""
import json
import queue
import threading


class RosBleTransport:
    def __init__(self):
        import rclpy
        from std_msgs.msg import String
        self.rclpy = rclpy
        self.String = String
        rclpy.init()
        self.node = rclpy.create_node("jserd_ble_coordinator")
        self.publisher = self.node.create_publisher(String, "/tb1/ble/commands", 10)
        self.messages = queue.Queue()
        self.node.create_subscription(String, "/tb1/ble/replies",
                                      lambda m: self._receive("reply", m.data), 10)
        self.node.create_subscription(String, "/tb1/ble",
                                      lambda m: self._receive("event", m.data), 10)
        self.worker = threading.Thread(target=rclpy.spin, args=(self.node,), daemon=True)
        self.worker.start()

    def _receive(self, kind, data):
        try:
            self.messages.put((kind, json.loads(data)))
        except (ValueError, TypeError):
            self.messages.put(("malformed", {"topic": kind, "raw": data}))

    def send(self, command):
        msg = self.String()
        msg.data = json.dumps(command, separators=(",", ":"))
        self.publisher.publish(msg)

    def receive(self, timeout):
        try:
            return self.messages.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self):
        self.node.destroy_node()
        self.rclpy.shutdown()
        self.worker.join(timeout=2)
