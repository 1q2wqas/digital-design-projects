-- This is the code for the "Data Processor"
-- Designed and written by: Liang Hu and Barry Bai


library IEEE;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.common_pack.all;

entity dataConsume is
port (
  clk:          in std_logic;
  reset:        in std_logic;  -- synchronous reset
  start:        in std_logic;  -- goes high to signal data transfer
  numWords_bcd: in BCD_ARRAY_TYPE(2 downto 0);
  ctrlIn:       in std_logic;
  ctrlOut:      out std_logic;
  data:         in std_logic_vector(7 downto 0);
  dataReady:    out std_logic;
  byte:         out std_logic_vector(7 downto 0);
  seqDone:      out std_logic;
  maxIndex:     out BCD_ARRAY_TYPE(2 downto 0);
  dataResults:  out CHAR_ARRAY_TYPE(0 to RESULT_BYTE_NUM-1)  -- index 3 holds the peak
);
end dataConsume;


architecture behav of dataConsume is

  TYPE STATE_TYPE is (INIT, STATE1, STATE2, STATE3, STATE4, STATE5, STATE6, STATE7, STATE8, IDLE);
  SIGNAL curState, nextState : STATE_TYPE; 

  -- This signal is '1' when the current byte is greater than the existing peak
  signal peak_detected: std_logic;

  signal byte_reg_reset, byte_reg_enable: std_logic;
  signal byte_reg: std_logic_vector(7 downto 0);

  signal dataResults_reg_reset: std_logic;
  signal dataResults_reg_enable_peak: std_logic;
  signal dataResults_reg_enable_postPeak: std_logic;
  signal dataResults_reg: CHAR_ARRAY_TYPE(0 to RESULT_BYTE_NUM-1) := (x"00", x"00", x"00", x"00", x"00", x"00", x"00");

  signal shift_reg_reset, shift_reg_enable: std_logic;
  signal shift_reg: CHAR_ARRAY_TYPE(0 to 2) := (X"00", x"00", X"00");

  signal postPeakCounter_reg_reset, postPeakCounter_reg_enable: std_logic;
  signal postPeakCounter_reg: integer range 0 to 15;

  signal ctrlInDelayed_reg_enable: std_logic;
  signal ctrlInDelayed_reg: std_logic;
  signal ctrlIn_detected: std_logic;

  signal ctrlOut_reg_reset, ctrlOut_reg_enable: std_logic;
  signal ctrlOut_reg: std_logic;

  signal bcdCounter_reg_reset, bcdCounter_reg_enable: std_logic;
  signal bcdCounter_reg: BCD_ARRAY_TYPE(2 downto 0);

  signal maxIndex_reg_reset, maxIndex_reg_enable: std_logic;
  signal maxIndex_reg: BCD_ARRAY_TYPE(2 downto 0);

  begin

  -- ****************************************************************************************
  -- Register for the current byte
  -- This flip-flop stores the byte which has just arrived from the "Data Generator"
  byte_register: process(clk)
  begin
    if clk'EVENT and clk='1' then
      if byte_reg_reset='1' then
        byte_reg <= "00000000";
      elsif byte_reg_enable='1' then
        byte_reg <= data;
      end if;
    end if;
  end process;
  byte <= byte_reg;
  
  

  -- ****************************************************************************************
  -- Register for the data results
  -- Position 3 stores the peak byte
  -- The 'enable' signals can control where the byte is stored in the register
  dataResults_register: process(clk)
  begin
    if clk'event and clk='1' then
      if dataResults_reg_reset='1' then
        dataResults_reg(0) <= x"00";
        dataResults_reg(1) <= x"00";
        dataResults_reg(2) <= x"00";
        dataResults_reg(3) <= x"00";
        dataResults_reg(4) <= x"00";
        dataResults_reg(5) <= x"00";
        dataResults_reg(6) <= x"00";
      elsif dataResults_reg_enable_peak='1' then  -- the case when the current byte is a peak
        dataResults_reg(6) <= shift_reg(0);  -- indices 6,5 & 4 store the bytes BEFORE the peak
        dataResults_reg(5) <= shift_reg(1);
        dataResults_reg(4) <= shift_reg(2);  -- index 4 stores the byte immediately BEFORE the peak
        dataResults_reg(3) <= byte_reg;      -- index 3 stores the peak
      elsif dataResults_reg_enable_postPeak='1' and postPeakCounter_reg < 3 then
        dataResults_reg(2 - postPeakCounter_reg) <= byte_reg; -- indices 0, 1 & 2 store the bytes AFTER the peak
      end if;
    end if;
  end process;
  dataResults <= dataResults_reg;
  
  
  
  -- ****************************************************************************************
  -- Combinational Module: peak_comparator
  -- Determines whether the current byte is greater than position 3 of the dataResults_reg
  peak_comparator: process(byte_reg, dataResults_reg(3))
  begin
    peak_detected <= '0';
    if UNSIGNED(byte_reg) > UNSIGNED(dataResults_reg(3)) then
      peak_detected <= '1';
    end if;
  end process;



  -- ****************************************************************************************
  -- Shift register
  -- The shift register stores the 3 bytes before the current byte
  -- The current byte may be a peak, so it's essential to know the previous 3 bytes at all times
  shift_register: process(clk)
  begin
      if clk'event and clk='1' then
        if shift_reg_reset='1' then
          shift_reg <= (x"00", x"00", x"00");
        elsif shift_reg_enable='1' then  -- perform the shifting operation when enabled
          shift_reg(0) <= shift_reg(1);
          shift_reg(1) <= shift_reg(2);  -- Position 1 stores the byte BEFORE the MOST RECENT byte
          shift_reg(2) <= byte_reg;      -- Position 2 stores the MOST RECENT byte
        end if;
      end if;
      
  end process;
  
  
  
  -- ****************************************************************************************
  -- Counter Register: postPeakCounter
  -- This counter enables the next byte to be stored at the correct index (after the peak) in dataResults_reg
  postPeakCounter: process(clk)
  begin
    if clk'event and clk='1' then
      if postPeakCounter_reg_reset='1' then  --synchronous active high reset
        postPeakCounter_reg <= 0;
      elsif postPeakCounter_reg_enable='1' and postPeakCounter_reg < 3 then
        postPeakCounter_reg <= postPeakCounter_reg + 1;
      end if;
    end if;
  end process;
  
  
  
  -- ****************************************************************************************
  -- Edge Detector Module
  -- This module will detect whether there is an edge (or transition) on the ctrlIn signal
  -- NOTE: The edge will be at the same time as the rising clock edge - ctrlIn may be read incorrectly
  --       Therefore, ctrlInDelayed_register must be DISABLED during the edge
  edgeDetector: process(clk)  -- This register stores a delayed version of ctrlIn
  begin
    if clk'event and clk='1' then
      if ctrlInDelayed_reg_enable = '1' then
        ctrlInDelayed_reg <= ctrlIn;  -- This register stores a delayed version of ctrlIn
      end if;
    end if;
  end process;
  ctrlIn_detected <= ctrlInDelayed_reg xor ctrlIn;  -- Either 0 or 1. 1 means that an edge was detected
  
  
  
  -- ****************************************************************************************
  -- Edge Generator Module
  -- This module will generate an edge (0 to 1 OR 1 to 0) on the ctrlOut signal
  edgeGenerator: process(clk)
  begin
      if clk'event and clk='1' then
        if ctrlOut_reg_reset = '1' then
          ctrlOut_reg <= '0';
        elsif ctrlOut_reg_enable = '1' then
          ctrlOut_reg <= not ctrlOut_reg;
        end if;
      end if;
  end process ;
  ctrlOut <= ctrlOut_reg;



  -- ****************************************************************************************
  -- BCD Counter Module
  -- Counts the number of bytes that have been supplied by the "Data Generator"
  -- This counter starts at [0, 0, 0] but it is incremented each time a byte is requested
  -- NOTE: the 1st byte corresponds to index 0 (indexing starts at zero)
  BCD_counter: process(clk)
  begin
    if clk'event and clk='1' then
      if bcdCounter_reg_reset='1' then  --synchronous active high reset
         bcdCounter_reg(2) <="0000";
         bcdCounter_reg(0) <="0000";
         bcdCounter_reg(1) <="0000";
           
      elsif bcdCounter_reg_enable='1' and bcdCounter_reg(2) <= "1010" then  -- prevents overflow
        if bcdCounter_reg(1) = "1001" and bcdCounter_reg(0) = "1001" then
          bcdCounter_reg(2) <= std_logic_vector (UNSIGNED(bcdCounter_reg(2)) + 1) ;
          bcdCounter_reg(1) <= "0000";
          bcdCounter_reg(0) <= "0000";
        elsif bcdCounter_reg(0) = "1001"then
          bcdCounter_reg(1) <= std_logic_vector (UNSIGNED(bcdCounter_reg(1)) + 1) ;
          bcdCounter_reg(0) <= "0000";
        else 
          bcdCounter_reg(0) <= std_logic_vector (UNSIGNED(bcdCounter_reg(0)) + 1);
        end if;
      end if;
    end if;
  end process;
  
  
  
  -- ****************************************************************************************
  -- maxIndex Register
  -- This register will hold the BCD index of the peak byte 
  -- For example: If the peak was the 6th byte, this register will store 5 in BCD format
  -- NOTE: the 1st byte corresponds to index 0 (indexing starts at zero)
  maxIndex_register: process(clk)
  begin
    if clk'event and clk='1' then
      if maxIndex_reg_reset = '1' then
        maxIndex_reg(0) <= "0000";
        maxIndex_reg(1) <= "0000";
        maxIndex_reg(2) <= "0000";
      elsif maxIndex_reg_enable = '1' then
        maxIndex_reg(0) <= bcdCounter_reg(0);
        maxIndex_reg(1) <= bcdCounter_reg(1);
        maxIndex_reg(2) <= bcdCounter_reg(2);
      end if;
    end if;
  end process;
  -- Connect the maxIndex REGISTER to the maxIndex PORT
  maxIndex(0) <= maxIndex_reg(0);
  maxIndex(1) <= maxIndex_reg(1);
  maxIndex(2) <= maxIndex_reg(2);
  
  
  
  
  
  -- ****************************************************************************************
  -- FSM Controller
  -- ****************************************************************************************
  -- This controller ...
  --                 - will send CONTROL SIGNALS to the rest of the system (i.e. the datapath)
  --                 - will also receive STATUS SIGNALS from the rest of the system
  --                 - is a hybrid of a Moore and a Mealy machine (but mainly Moore)
  
  state_register: PROCESS(clk)
  begin
    if clk'event and clk='1' then
      if reset = '1' then  -- synchronous active high reset
        curState <= INIT; 
      else
        curState <= nextState;
      end if;
    end if;
  end process;
  
  nextStateLogic: PROCESS(curState, start, ctrlIn_detected, peak_detected)
  begin
    case curstate is
      when INIT =>
        if start='1' then
          nextState <= STATE1;
        else
          nextState <= INIT;
        end if;
      when STATE1 =>
        nextState <= STATE2;
      when STATE2 =>
        if ctrlIn_detected = '1'then
          nextState <= STATE3;
        else
          nextState <= STATE2;
        end if;
      when STATE3 =>
        if peak_detected = '1' then
          nextState <= STATE4;
        else
          nextState <= STATE6;
        end if;
      when STATE4 =>
        nextState <= STATE5;
      when STATE5 =>
        nextState <= IDLE;
      when STATE6 =>
        nextState <= STATE7;
      when STATE7 =>
        nextState <= IDLE;
      when STATE8 =>
        if start = '1' then
          nextState <= STATE1;
        else
          nextState <= STATE8;
        end if;
      when IDLE =>
        if start='1' and bcdCounter_reg /= numWords_bcd then
          nextState <= STATE1;
        elsif bcdCounter_reg = numWords_bcd then
          nextState <= STATE8;
        else
          nextState <= IDLE;
        end if;
      when others =>
        nextState <= INIT;

    end case;
  end process; -- FSM nextStateLogic
  
  -- FSM Combinational Module - sends control signals to the 'datapath'
  control_out: PROCESS(curState, ctrlIn_detected, start)
  begin
    -- Initially set all control signals to '0'
    dataReady <= '0';  -- this is a port
    seqDone <= '0';  -- this is a port
    
    byte_reg_enable <= '0';
    byte_reg_reset <= '0';
    dataResults_reg_reset <= '0';
    dataResults_reg_enable_peak <= '0';
    dataResults_reg_enable_postPeak <= '0';
    shift_reg_reset <= '0';
    shift_reg_enable <= '0';
    postPeakCounter_reg_reset <= '0';
    postPeakCounter_reg_enable <= '0';
    ctrlInDelayed_reg_enable <= '0';
    ctrlOut_reg_reset <= '0';
    ctrlOut_reg_enable <= '0';
    bcdCounter_reg_reset <= '0';
    bcdCounter_reg_enable <= '0';
    maxIndex_reg_reset <= '0';
    maxIndex_reg_enable <= '0';
  
    case curState is
      when INIT =>
        byte_reg_reset <= '1';
        dataResults_reg_reset <= '1';
        shift_reg_reset <= '1';
        postPeakCounter_reg_reset <= '1';
        ctrlOut_reg_reset <= '1';
        bcdCounter_reg_reset <= '1';
        maxIndex_reg_reset <= '1';
        
        ctrlInDelayed_reg_enable <= '1';
      when STATE1 =>
        ctrlOut_reg_enable <= '1';
      when STATE2 =>
        if ctrlIn_detected = '1' then
          byte_reg_enable <= '1';
        end if;
      when STATE3 =>
        dataReady <= '1';
      when STATE4 =>
        dataResults_reg_enable_peak <= '1';
        maxIndex_reg_enable <= '1';
      when STATE5 =>
        shift_reg_enable <= '1';
        postPeakCounter_reg_reset <= '1';
        bcdCounter_reg_enable <= '1';
      when STATE6 =>
        dataResults_reg_enable_postPeak <= '1';
      when STATE7 =>
        shift_reg_enable <= '1';
        postPeakCounter_reg_enable <= '1';
        bcdCounter_reg_enable <= '1';
      when STATE8 =>
        seqDone <= '1';
        if start = '1' then  -- same as INIT - reset everything
          byte_reg_reset <= '1';
          dataResults_reg_reset <= '1';
          shift_reg_reset <= '1';
          postPeakCounter_reg_reset <= '1';
          ctrlOut_reg_reset <= '1';
          bcdCounter_reg_reset <= '1';
          maxIndex_reg_reset <= '1';
        
          ctrlInDelayed_reg_enable <= '1';
        end if;
        
      when OTHERS =>
        ctrlInDelayed_reg_enable <= '1';
    end case;
  
  end process; -- control_out
 
end; --behav