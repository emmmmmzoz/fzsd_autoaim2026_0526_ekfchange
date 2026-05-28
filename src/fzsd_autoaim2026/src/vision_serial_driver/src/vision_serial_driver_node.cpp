#include "../include/vision_serial_driver/vision_serial_driver_node.hpp"

serial_driver_node::serial_driver_node(std::string device_name, std::string node_name)
    : rclcpp::Node(node_name), vArray{new visionArray}, rArray{new robotArray},
      dev_name{new std::string(device_name)},
      portConfig{new SerialPortConfig(115200, FlowControl::NONE, Parity::NONE, StopBits::ONE)}, ctx{IoContext(2)}
{
  // Read serial device from ROS parameter instead of hard-coding it.
  std::string param_device_name = this->declare_parameter("device_name", device_name);
  *dev_name = param_device_name;
  RCLCPP_INFO(get_logger(), "节点:/%s启动, 串口设备:%s", node_name.c_str(), dev_name->c_str());
  muzzleSpeedFilter.Size=10;
  // 清零数组
  memset(vArray->array, 0, sizeof(visionArray));
  memset(rArray->array, 0, sizeof(robotArray));


  // 设置重启计时器1hz.
  reopenTimer = create_wall_timer(
      1s, std::bind(&serial_driver_node::serial_reopen_callback, this));

  // 设置发布计时器500hz.
  publishTimer = create_wall_timer(
      2ms, std::bind(&serial_driver_node::robot_callback, this));

  // TF broadcaster
  timestamp_offset_ = this->declare_parameter("timestamp_offset", 0.00591);
  tf_broadcaster_ = std::make_unique<tf2_ros::TransformBroadcaster>(*this);

  VelControl = this->declare_parameter("vel_control", 0);
  color =  this->declare_parameter("my_color", 0);


  // Detect parameter client

  // 发布Robot信息.
  publisher = create_publisher<vision_interfaces::msg::Robot>(
      "/serial_driver/robot", rclcpp::SensorDataQoS());
  gameStatePublisher = create_publisher<vision_interfaces::msg::GameState>(
    "/serial_driver/game_state", rclcpp::SensorDataQoS());

    //订阅导航信息.
  navSub = create_subscription<geometry_msgs::msg::Twist>(
      "/red_standard_robot1/cmd_vel",rclcpp::SensorDataQoS(),std::bind(&serial_driver_node::nav_callback, this, std::placeholders::_1));

  // 订阅AutoAim信息.
  autoAimSub = create_subscription<vision_interfaces::msg::AutoAim>(
      "/serial_driver/aim_target", rclcpp::SensorDataQoS(), std::bind(&serial_driver_node::auto_aim_callback, this, std::placeholders::_1));


  navpublisher = create_publisher<std_msgs::msg::UInt8>(
      "/nav2_command", rclcpp::SensorDataQoS());

  aimpublisher = create_publisher<vision_interfaces::msg::Robot>(
      "/aim_target_msg", rclcpp::SensorDataQoS());

  // Send cached command at a fixed rate to avoid timing jitter.
  writeTimer = create_wall_timer(
    2ms, std::bind(&serial_driver_node::serial_write_callback, this));

  // Start serial read thread with controlled lifecycle (no detach).
  running_ = true;
  serialReadThread = std::thread(&serial_driver_node::serial_read_thread, this);
}

serial_driver_node::~serial_driver_node()
{
  // Signal the read thread to stop.
  running_ = false;
  // Close serial port first to unblock any pending receive() call,
  // so the read thread can exit its loop and be joined safely.
  if (serialDriver.port()->is_open())
  {
    serialDriver.port()->close();
  }
  if (serialReadThread.joinable()) {
    serialReadThread.join();
  }
}

void serial_driver_node::serial_reopen_callback()
{
  // 串口失效时尝试重启
  if (!isOpen)
  {
    try
    {
      RCLCPP_WARN(get_logger(), "重启串口:%s...", dev_name->c_str());
      serialDriver.init_port(*dev_name, *portConfig);
      serialDriver.port()->open();
      isOpen = serialDriver.port()->is_open();
    }
    catch (const std::system_error &error)
    {
      RCLCPP_ERROR_THROTTLE(get_logger(), *get_clock(), 2000, "打开串口:%s失败", dev_name->c_str());
      isOpen = false;
    }
    if (isOpen)
      RCLCPP_INFO(get_logger(), "打开串口:%s成功", dev_name->c_str());
  }
}

void serial_driver_node::serial_read_thread()
{
  while (running_ && rclcpp::ok())
  {
    std::vector<uint8_t> head(2);
    std::vector<uint8_t> robotData(sizeof(rArray->array) - 2);
    if (isOpen)
    {
      try
      {
        serialDriver.port()->receive(head);
        if (head[0] == 0xA5 && head[1] == 0x00)
        { // 包头为0xA5
          serialDriver.port()->receive(robotData);
          robotData.resize(sizeof(rArray->array));
          robotData.insert(robotData.begin(), head[1]);
          robotData.insert(robotData.begin(), head[0]);
          // Protect shared serial receive buffer and filter across callbacks and read thread.
          {
            std::lock_guard<std::mutex> lock(rArray_mutex_);
            float lastSpeed = rArray->msg.muzzleSpeed;
            memcpy(rArray->array, robotData.data(), sizeof(rArray->array));
            rArray->msg.muzzleSpeed = rArray->msg.muzzleSpeed > 15 ? rArray->msg.muzzleSpeed : 15.0;
            if(rArray->msg.muzzleSpeed != lastSpeed)
              muzzleSpeedFilter.update(rArray->msg.muzzleSpeed);
          }
        }
      }
      catch (const std::exception &error)
      {
        RCLCPP_ERROR_THROTTLE(get_logger(), *get_clock(), 2000, "读取串口时发生错误.");
        isOpen = false;
      }
    }
  }
}

void serial_driver_node::serial_write(uint8_t *data, size_t len)
{
  try
  {
    std::vector<uint8_t> tempData(data, data + len);
    serialDriver.port()->send(tempData);
  }
  catch (const std::exception &error)
  {
    RCLCPP_ERROR_THROTTLE(get_logger(), *get_clock(), 2000, "写入串口时发生错误.");
    isOpen = false;
  }
}


void serial_driver_node::serial_write_callback()
{
  if (isOpen)
  {
    // Copy vArray under lock, then send outside lock to avoid blocking callbacks.
    visionArray local_vArray;
    {
      std::lock_guard<std::mutex> lock(vArray_mutex_);
      memcpy(&local_vArray, vArray, sizeof(visionArray));
    }
    local_vArray.msg.head = 0xA5;
    serial_write(local_vArray.array, sizeof(local_vArray.array));
  }
  else
  {
    RCLCPP_WARN_THROTTLE(get_logger(), *get_clock(), 2000, "串口未打开, 无法发送数据");
  }
}


void serial_driver_node::nav_callback(const geometry_msgs::msg::Twist::SharedPtr Msg) {
  if (isOpen)
  {
    // Protect shared vArray write from concurrent timer and aim callback.
    std::lock_guard<std::mutex> lock(vArray_mutex_);
    // 这里将导航速度方向取反，以匹配下位机/协议要求
    vArray->msg.vx = -Msg->linear.x;
    vArray->msg.vy = -Msg->linear.y;
    vArray->msg.wz = Msg->angular.z;
  }
}

void serial_driver_node::auto_aim_callback(const vision_interfaces::msg::AutoAim vMsg)
{
 if (isOpen)
  {
    // Update cached vArray only; serial_write_callback sends at a fixed rate
    // to reduce timing jitter on the UART command stream.
    {
      std::lock_guard<std::mutex> lock(vArray_mutex_);
      vArray->msg.fire = vMsg.fire;
      vArray->msg.gyroscope = vMsg.gyroscope;
      vArray->msg.aimPitch = vMsg.aim_pitch;  // 度
      vArray->msg.aimYaw = vMsg.aim_yaw;  // 度
      vArray->msg.tracking = vMsg.tracking;
      vArray->msg.aimPVel = vMsg.aim_p_vel;  // 度/秒
      vArray->msg.aimYVel = vMsg.aim_y_vel;  // 度/秒
      vArray->msg.vel_control = VelControl;
      vArray->msg.head = 0xA5;
    }

    auto aimmsg = vision_interfaces::msg::Robot();
    aimmsg.self_pitch = vMsg.aim_pitch;
    aimmsg.self_yaw = vMsg.aim_yaw;
    aimpublisher->publish(aimmsg);

    RCLCPP_INFO_THROTTLE(get_logger(), *get_clock(), 500,
      "aimYaw: %.2f, aimPitch: %.2f, selfYaw: %.2f, selfPitch: %.2f",
      vMsg.aim_yaw, vMsg.aim_pitch, rArray->msg.robotYaw, rArray->msg.robotPitch);
  }
}

void serial_driver_node::robot_callback()
{
  if (isOpen)
  {
    try
    {
      // Copy rArray fields and filtered muzzle speed under lock.
      double local_self_yaw, local_self_pitch, local_muzzle_speed, filtered_speed;
      int local_mode;
      int local_current_robot_quantity, local_blood_warn_state, local_game_process;
      float local_current_state_left_time;
      uint8_t local_is_success_ourpreempt, local_is_success_enemypreempt;
      uint8_t local_foe_color;
      {
        std::lock_guard<std::mutex> lock(rArray_mutex_);
        local_mode = rArray->msg.mode;
        local_self_yaw = rArray->msg.robotYaw;
        local_self_pitch = rArray->msg.robotPitch;
        local_muzzle_speed = rArray->msg.muzzleSpeed;
        local_current_robot_quantity = rArray->msg.current_robot_quantity;
        local_blood_warn_state = rArray->msg.blood_warn_state;
        local_game_process = rArray->msg.game_process;
        local_current_state_left_time = rArray->msg.current_state_left_time;
        local_is_success_ourpreempt = rArray->msg.is_success_ourpreempt;
        local_is_success_enemypreempt = rArray->msg.is_success_enemypreempt;
        // Read foe color from serial protocol instead of hard-coding it.
        // Protocol foeColor field: 0 = enemy is blue, 1 = enemy is red.
        local_foe_color = rArray->msg.foeColor;
        // Read filtered speed under the same lock that protects filter updates.
        filtered_speed = local_muzzle_speed;
        muzzleSpeedFilter.get_avg(filtered_speed);
      }

      auto msg = vision_interfaces::msg::Robot();
      auto game_state_msg = vision_interfaces::msg::GameState();
      auto state_msg = std_msgs::msg::UInt8();
      msg.mode = local_mode;
      // Protocol foeColor semantics: 0 = enemy is blue, 1 = enemy is red.
      msg.foe_color = local_foe_color;
      msg.self_yaw = local_self_yaw;
      msg.self_pitch = local_self_pitch;

      state_msg.data = 0;  // data field removed from protocol

      // Apply muzzle speed filter with fallback to raw value.
      msg.muzzle_speed = (filtered_speed > 12.0) ? filtered_speed : local_muzzle_speed;
      if (msg.muzzle_speed < 12.0)
      {
        msg.muzzle_speed = 20.0;
      }

      game_state_msg.current_robot_quantity = local_current_robot_quantity;
      game_state_msg.blood_warn_state = local_blood_warn_state;
      game_state_msg.game_process = local_game_process;
      game_state_msg.current_state_left_time = local_current_state_left_time;
      game_state_msg.is_success_ourpreempt = local_is_success_ourpreempt;
      game_state_msg.is_success_enemypreempt = local_is_success_enemypreempt;


      publisher->publish(msg);


      gameStatePublisher->publish(game_state_msg);
      navpublisher->publish(state_msg);
      geometry_msgs::msg::TransformStamped t;
      timestamp_offset_ = this->get_parameter("timestamp_offset").as_double();
      t.header.stamp = this->now() + rclcpp::Duration::from_seconds(timestamp_offset_);
      t.header.frame_id = "aim_odom";
      t.child_frame_id = "aim_gimbal_link";
      tf2::Quaternion q;
      q.setRPY(0, local_self_pitch*3.1415926535/180.0, local_self_yaw*3.1415926535/180.0);
      t.transform.rotation = tf2::toMsg(q);
      tf_broadcaster_->sendTransform(t);
    }
    catch (const std::exception &ex)
    {
      RCLCPP_ERROR_THROTTLE(
          get_logger(), *get_clock(), 20, "处理串口数据时发生错误: %s", ex.what());
    }
  }
}

int main(int argc, char *argv[])
{
  rclcpp::init(argc, argv);
  // device_name default; overridable via ROS parameter or params-file (node_params.yaml).
  std::string dev_name = "/dev/ttyACM0";
  auto node = std::make_shared<serial_driver_node>(dev_name, "serial_driver");
  rclcpp::spin(node);
  rclcpp::shutdown();
  return 0;
}
