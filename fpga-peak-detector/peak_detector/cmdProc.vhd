library IEEE;
use IEEE.STD_LOGIC_1164.all;
use work.common_pack.all;
-- library UNISIM;
-- use UNISIM.VCOMPONENTS.all;
use ieee.std_logic_unsigned.all;

entity cmdProc is
  port (
    clk          : in std_logic;
    reset        : in std_logic;
    rxData       : in std_logic_vector(7 downto 0);
    rxnow        : in std_logic;
    rxdone       : out std_logic := '0';
    ovErr        : in std_logic;
    framErr      : in std_logic;
    txData       : out std_logic_vector(7 downto 0);
    txnow        : out std_logic := '0';
    txdone       : in std_logic;
    start        : out std_logic := '0';
    numWords_bcd : out BCD_ARRAY_TYPE(2 downto 0);
    dataReady    : in std_logic;
    byte         : in std_logic_vector(7 downto 0);
    maxIndex     : in BCD_ARRAY_TYPE(2 downto 0);
    dataResults  : in CHAR_ARRAY_TYPE(0 to RESULT_BYTE_NUM - 1);
    seqDone      : in std_logic
  );
end cmdProc;

architecture Behavioral of cmdProc is
  type state_type is
  (
  INIT,
  NNN_Received,
  mid,
  Done,
  C_R,
  L_F,
  LCR,
  LLF,
  L_SPC,
  L_command_1,
  L_command_2,
  PCR,
  PLF,
  P_SPC,
  P_peakvalue_1,
  P_peakvalue_2,
  P_command,
  NNN_tran,
  Echo,
  compare,
  NNN_Stored,
  waiting_byte,
  output_data_1,
  output_data_2,
  output_data_3,
  output_code,
  output_code_PL,
  tx_feedback,
  tx_feedback_PL,
  tx_feedback_finish,
  new_line_1,
  new_line_2,
  output_count,
  finish_output,
  have_byte,
  waiting,
  waiting_fin

  );

  signal curState, nextState             : state_type;
  signal reg_command                     : std_logic_vector(7 downto 0);
  signal num_digit_NNN                   : std_logic_vector(1 downto 0) := "00";
  signal reg_numWords_bcd                : BCD_ARRAY_TYPE(2 downto 0);
  signal do_er, df_er                    : std_logic := '0';
  signal reg_NNN_0, reg_NNN_1, reg_NNN_2 : std_logic_vector(3 downto 0);
  signal ANNN_Available                  : std_logic := '0';
  signal en_Aa, en_A, en_P, en_L         : std_logic := '0';
  signal en_store                        : std_logic := '0';
  signal en_NNN_1, en_NNN_2              : std_logic;
  signal en_feedback, en_echo            : std_logic;
  signal reg_rxdone                      : std_logic;
  signal tx_counter                      : integer range 0 to RESULT_BYTE_NUM := 0;
  signal sub_state                       : integer range 0 to 1               := 0;
  signal byte_store                      : std_logic_vector(7 downto 0);
  signal counting_num                    : std_logic;
  signal output_num                      : std_logic_vector(3 downto 0);
  signal en_new_line, en_output_code     : std_logic;
  signal en_output_space                 : std_logic;
  signal en_tran                         : std_logic;
  signal en_line_1, en_line_2            : std_logic;
  signal reg_start                       : std_logic;
  signal en_p_new, en_l_new              : std_logic;
  signal en_finish                       : std_logic;
  signal counting_output                 : std_logic_vector(13 downto 0);
  signal regnow                          : std_logic;
  signal reg_maxIndex                    : BCD_ARRAY_TYPE(2 downto 0);
  signal reg_dataResults                 : CHAR_ARRAY_TYPE(0 to RESULT_BYTE_NUM - 1);
  signal en_l_lf, en_p_lf                : std_logic;
  signal en_l_spc, en_p_spc              : std_logic;
  signal en_l_1st, en_l_2nd              : std_logic;
  signal en_p_com                        : std_logic;
  signal en_CR, en_LF                    : std_logic;
  signal L_num                           : integer range 0 to 7 := 0;
  signal P_num                           : integer range 0 to 3 := 3;
  signal en_p_pkvl_1, en_p_pkvl_2        : std_logic;
  signal en_e_other, en_ee_other         : std_logic;
  signal en_e_receive, en_d_receive      : std_logic;

  constant CR        : std_logic_vector(7 downto 0) := x"0D";
  constant LF        : std_logic_vector(7 downto 0) := x"0A";
  constant SPC       : std_logic_vector(7 downto 0) := x"20";
  constant digit_NNN : std_logic_vector(1 downto 0) := "10";

begin
  -- This process is used to control the state transitions of the command processor.
  cmdProc_nextState : process (clk)
  begin
    if rising_edge(clk) then
      if reset = '1' then
        nextState           <= INIT;
        start               <= '0';
        reg_command         <= (others => '0');
        en_A                <= '0';
        en_L                <= '0';
        en_P                <= '0';
        en_Aa               <= '0';
        reg_NNN_0           <= (others => '0');
        reg_NNN_1           <= (others => '0');
        reg_NNN_2           <= (others => '0');
        num_digit_NNN       <= (others => '0');
        en_NNN_1            <= '0';
        en_NNN_2            <= '0';
        en_store            <= '0';
        num_digit_NNN       <= "00";
        reg_numWords_bcd(0) <= (others => '0');
        reg_numWords_bcd(1) <= (others => '0');
        reg_numWords_bcd(2) <= (others => '0');
        numWords_bcd(0)     <= (others => '0');
        numWords_bcd(1)     <= (others => '0');
        numWords_bcd(2)     <= (others => '0');
        ANNN_Available      <= '0';
        txData              <= (others => '0');
        en_feedback         <= '0';
        en_echo             <= '0';
        en_l_lf             <= '0';
        en_p_lf             <= '0';
        en_l_spc            <= '0';
        en_p_spc            <= '0';
        en_l_1st            <= '0';
        en_l_2nd            <= '0';
        en_p_com            <= '0';
        en_CR               <= '0';
        en_LF               <= '0';
        L_num               <= 0;
        P_num               <= 3;
        en_p_pkvl_1         <= '0';
        en_p_pkvl_2         <= '0';
        en_ee_other         <= '0';
        en_e_other          <= '0';
      else
        case curState is
            -- This is the initial state where the input is judged and if it is a conforming
            -- command such as A,a,P,p,L,l it is processed accordingly. For inputs other than
            -- conforming commands will direct Echo
          when INIT =>
            if rxnow = '1' then
              if rxData = "01000001" or rxData = "01100001" or rxData = "01010000" or rxData = "01110000" or rxData = "01001100" or rxData = "01101100" then
                reg_command <= rxData;
                nextState   <= compare;
              else
                en_e_other  <= '1';
                en_ee_other <= '1';
                en_feedback <= '1';
                nextState   <= Echo;
              end if;
            end if;

            -- This state is used to compare the received command with the conforming commands.
            -- All matching commands will be echoed first.
          when compare =>
            if reg_command = "01000001" or reg_command = "01100001" then -- A,a
              nextState   <= Echo;
              en_Aa       <= '1'; -- Control signal to make the state to go to Done state
              en_A        <= '1'; -- Control signal to make the state to go to NNN_Received state
              en_feedback <= '1'; -- Control signal to make the state to go to tx_feedback state
            elsif reg_command = "01010000" or reg_command = "01110000" then -- P,p
              if ANNN_Available = '1' and regnow = '1' then
                en_P        <= '1';
                en_feedback <= '1';
                nextState   <= Echo;
              else
                en_e_other  <= '1';
                en_ee_other <= '1';
                en_feedback <= '1';
                nextState   <= Echo;
              end if;
            elsif reg_command = "01001100" or reg_command = "01101100" then -- L,l
              if ANNN_Available = '1' and regnow = '1' then
                en_L        <= '1';
                en_feedback <= '1';
                nextState   <= Echo;
              else
                en_e_other  <= '1';
                en_ee_other <= '1';
                en_feedback <= '1';
                nextState   <= Echo;
              end if;
            else -- If the command is not conforming, it will be directed to INIT state
              en_A        <= '0';
              en_Aa       <= '0';
              en_feedback <= '0';
              nextState   <= INIT;

            end if;

            -- This state is used to echo the received character.
          when Echo =>
            if en_feedback = '1' then -- If the feedback is enabled, the received character will be echoed
              txnow       <= '1'; -- The sent data can be read by the tx module
              txData      <= rxData; -- The received data is sent to the tx module
              en_feedback <= '0'; -- Zero the signal
              en_echo     <= '1'; -- Enable the echo signal to goback to Echo state again
              nextState   <= tx_feedback;
            elsif en_feedback = '0' then
              if en_Aa = '1' then -- If the command is A,a, the state will go to Done state
                nextState <= Done;
                en_Aa     <= '0';
              elsif en_ee_other = '1' then -- If the command is not conforming, the state will go to Done state
                nextState   <= Done;
                en_ee_other <= '0';
              elsif en_e_receive = '1' then -- If the input number of NNN is conforming, the state will go to Done state
                nextState    <= Done;
                en_e_receive <= '0';

              elsif en_P = '1' then
                en_p_new  <= '1';
                en_P      <= '0';
                nextState <= Done;
              elsif en_L = '1' then
                en_l_new  <= '1';
                en_L      <= '0';
                nextState <= Done;
              end if;
            else
              txnow       <= '0';
              txData      <= rxData;
              en_feedback <= '0';
              en_echo     <= '0';
              nextState   <= Echo;
            end if;

          when Done =>
            if en_A = '1' then -- If the command is A,a, the state will go to NNN_Received state
              nextState <= NNN_Received;
              en_A      <= '0';
            elsif en_e_other = '1' then -- If the command is not conforming, the state will go to INIT state
              nextState  <= INIT;
              en_e_other <= '0';
            elsif en_d_receive = '1' then -- If the input number of NNN is conforming, the state will go to mid state then NNN_Received state
              nextState    <= mid;
              en_d_receive <= '0';
            elsif en_store = '1' then -- If the all input number of NNN is conforming, the state will go to NNN_Stored state
              if reg_NNN_2 = "0000" and reg_NNN_1 = "0000"and reg_NNN_0 = "0000" then
                nextState <= INIT; -- If the input number of NNN is invalid (all zero), the state will go to INIT state
              else
                nextState     <= NNN_Stored; -- If the input number of NNN is valid, the three digit number will be stored
                en_store      <= '0';
                num_digit_NNN <= "00";
              end if;
            elsif en_p_new = '1' then
              nextState <= tx_feedback_PL;
            elsif en_l_new = '1' then
              nextState <= tx_feedback_PL;
            else
              nextState     <= Done;
              en_store      <= '0';
              num_digit_NNN <= "00";
              en_A          <= '0';
              en_e_other    <= '0';
              en_d_receive  <= '0';
            end if;

            -- This state is used to wait for the received signal to be stable.
          when mid =>
            if rxnow = '0' then
              nextState <= NNN_Received;
            else -- If the received signal is not stable, the state will go to mid state again
              nextState <= mid;
            end if;

            -- This state is used to receive the three digit number of NNN, and store it in the reg_NNN_0, reg_NNN_1, reg_NNN_2
          when NNN_Received =>
            if rxnow = '1' then -- If a new data is sent, the character will be stored 
              if rxData >= "00110000" and rxData <= "00111001" then -- Check whether the received data is a number
                if num_digit_NNN = "00" then -- If the first digit is received, the data will be stored in reg_NNN_0
                  reg_NNN_0     <= rxData(3 downto 0);
                  num_digit_NNN <= num_digit_NNN + 1;
                  en_feedback   <= '1';
                  en_NNN_1      <= '0';
                  en_e_receive  <= '1';
                  en_d_receive  <= '1';
                  nextState     <= Echo;
                elsif num_digit_NNN = "01" then
                  if en_NNN_1 = '0' then
                    en_NNN_1 <= '1';
                  else -- If the second digit is received, the data will be stored in reg_NNN_1
                    reg_NNN_1 <= rxData(3 downto 0);
                    -- en_NNN_N      <= '1';
                    num_digit_NNN <= num_digit_NNN + 1;
                    nextState     <= Echo;
                    en_feedback   <= '1';
                    en_NNN_1      <= '0';
                    en_NNN_2      <= '0';
                    en_e_receive  <= '1';
                    en_d_receive  <= '1';
                    nextState     <= Echo;
                  end if;
                elsif num_digit_NNN = "10" then
                  if en_NNN_2 = '0' then
                    en_NNN_2 <= '1';
                  else -- If the third digit is received, the data will be stored in reg_NNN_2
                    reg_NNN_2   <= rxData(3 downto 0);
                    en_store    <= '1';
                    en_NNN_2    <= '0';
                    en_feedback <= '1';

                    ANNN_Available <= '0';
                    en_line_1      <= '0';
                    en_line_2      <= '0';

                    en_e_receive <= '1';
                    nextState    <= Echo;
                  end if;
                else -- If the received data is not a number, the state will go to INIT state
                  reg_NNN_0      <= (others => '0');
                  reg_NNN_1      <= (others => '0');
                  reg_NNN_2      <= (others => '0');
                  en_NNN_1       <= '0';
                  en_NNN_2       <= '0';
                  num_digit_NNN  <= "00";
                  nextState      <= NNN_Received;
                  en_store       <= '0';
                  ANNN_Available <= '0';
                  en_feedback    <= '0';
                  en_d_receive   <= '0';
                  en_e_receive   <= '0';
                end if;
              else
                num_digit_NNN <= "00";
                nextState     <= INIT;
              end if;
            else
              nextState <= NNN_Received;
            end if;

            -- This state is used to store the received three digit number of NNN
          when NNN_Stored =>
            if txDone = '1' then
              reg_numWords_bcd(0) <= reg_NNN_2;
              reg_numWords_bcd(1) <= reg_NNN_1;
              reg_numWords_bcd(2) <= reg_NNN_0;
              nextState           <= NNN_tran;
            else
              nextState <= NNN_Stored;
            end if;

            -- This state is used to transmit the stored three digit number of NNN
          when NNN_tran =>
            numWords_bcd(0) <= reg_numWords_bcd(0);
            numWords_bcd(1) <= reg_numWords_bcd(1);
            numWords_bcd(2) <= reg_numWords_bcd(2);
            ANNN_Available  <= '1';
            reg_command     <= (others => '0');
            counting_output <= ("000" & reg_NNN_0) * "1100100" + ("000" & reg_NNN_1) * "0001010" + reg_NNN_2;
            nextState       <= new_line_1;
            en_tran         <= '1';
            en_line_1       <= '0';

            -- This state is used to waiting the data-processor to output
          when waiting_byte =>
            start <= '0'; -- Stop sending more cycles of start signal to prevent errors in data-processor
            if dataReady = '1' then -- If the data-processor giving output on byte then move to the next state
              start        <= '0';
              nextState    <= have_byte;
              counting_num <= '0';
            elsif reg_start = '1' then -- If the check is wrong then back to initial
              start     <= '0';
              nextState <= INIT;
            elsif reg_start = '0' then -- If the check right but data-processor is not output then repeat the state
              nextState <= waiting_byte;
            else -- Back to the initial state
              reg_start <= '0';
              nextState <= INIT;
            end if;

            -- This state is to reset some signals and move to the next state
          when have_byte =>
            start     <= '0'; -- Stop sending more cycles of start signal to prevent errors in data-processor
            reg_start <= '1';
            nextState <= output_data_1;

            -- This state is to counting the numbers to repeat output
          when output_count =>
            -- If the signal shows "00000000000000" means the all the byte have been outputted
            if counting_output = "00000000000000" then
              nextState <= finish_output;
            else -- Means some of the byte haven't output
              counting_output <= counting_output - 1;
              reg_start       <= '0';
              start           <= '1'; -- Giving the data-processor a signal to start working
              nextState       <= waiting_byte;
            end if;

            -- This state output the first digit
          when output_data_1 =>
            output_num <= byte(7 downto 4); -- Spit the first digit
            nextState  <= output_code;

            -- This state output the second digit
          when output_data_2 =>
            counting_num <= '1';
            output_num   <= byte(3 downto 0); -- Split the second digit
            nextState    <= output_code;

            -- This state output the space after two digits
          when output_data_3 =>
            if txDone = '1' then -- Make sure the Tx have finished the output
              en_output_space <= '1';
              txData          <= "00100000"; -- ASCII code for a space
              txnow           <= '1'; -- Give signal to start Tx output
              nextState       <= tx_feedback;
              counting_num    <= '0';
            else -- Repeating the current state
              nextState <= output_data_3;
            end if;

          when output_code =>
            if txDone = '1' then -- Make sure the Tx have finished the output
              txnow          <= '1'; -- Give signal to start Tx output
              en_output_code <= '1';
              if output_num  <= "1001" then -- Check if the output is a digit from 0 to 9
                txData         <= ("0011" & output_num); -- Make the output an ASCII code
              elsif output_num > "1001" then -- check if the output is a digit in Hexadecimal from A-F
                txData <= ("0100" & (output_num - "1001"));
              else -- Reset and back to initial state
                output_num <= "0000";
                nextState  <= INIT;
              end if;
              nextState <= tx_feedback;
            else -- Repeating the current state
              nextState <= output_code;
            end if;

          when tx_feedback =>
            txnow <= '0'; -- Give signal to stop Tx output
            if txDone = '1' then -- Make sure the Tx have finished the output
              -- Check the marker signals and judge the right state to move into
              if en_echo = '1' then -- If the echo signal is enabled, the state will go to Echo state
                nextState <= Echo;
                en_echo   <= '0';
              elsif en_output_space = '1' then
                en_output_space <= '0';
                counting_num    <= '0';
                nextState       <= output_count;
              elsif en_line_1 = '1' then
                en_line_1 <= '0';
                nextState <= new_line_2;
              elsif en_line_2 = '1' then
                en_line_2 <= '0';
                if en_tran = '1' then
                  en_tran         <= '0';
                  counting_output <= counting_output;
                  nextState       <= output_count;
                elsif en_finish = '1' then
                  en_finish <= '0';
                  nextState <= compare;
                else
                  en_tran   <= '0';
                  en_finish <= '0';
                  nextState <= INIT;
                end if;
              elsif en_output_code = '1' then
                en_output_code <= '0';
                if counting_num = '0' then
                  counting_num <= '1';
                  nextState    <= output_data_2;
                elsif counting_num = '1' then
                  nextState <= output_data_3;
                else
                  counting_num <= '0';
                  nextState    <= INIT;
                end if;
              else -- Back to initial
                en_echo         <= '0';
                en_output_space <= '0';
                en_line_1       <= '0';
                en_line_2       <= '0';
                en_output_code  <= '0';
                nextState       <= INIT;
              end if;
            else -- Repeating the current state
              nextState <= tx_feedback;
            end if;

          when new_line_1 =>
            txnow     <= '1'; -- Give signal to start Tx output
            txData    <= "00001010"; -- ASCII code for nextline
            en_line_1 <= '1';
            nextState <= tx_feedback;

          when new_line_2 =>
            if txDone = '1' then -- Make sure the Tx have finished the output
              txnow     <= '1'; -- Give signal to start Tx output
              txData    <= "00001101"; -- ASCII code for enter
              nextState <= tx_feedback;
              en_line_2 <= '1';
            else -- Repeating the current state
              nextState <= new_line_2;
            end if;

          when tx_feedback_PL =>
            txnow <= '0'; -- Give signal to stop Tx output
            if txDone = '1' then -- Make sure the Tx have finished the output
              if en_l_new = '1' then
                en_l_new <= '0';
                if L_num = 0 then -- If the output is the first digit of the L command, output carriage returns and line feeds
                  reg_command <= (others => '0');
                  nextState   <= LCR;
                else -- If the output is not the first byte of the L command, output L digits
                  nextState <= L_command_1;
                end if;
              elsif en_l_lf = '1' then -- Output a line feed
                en_l_lf   <= '0';
                nextState <= LLF;
              elsif en_l_1st = '1' then -- Output the first digit of the L
                en_l_1st  <= '0';
                nextState <= L_command_1;
              elsif en_l_2nd = '1' then -- Output the second digit of the L
                en_l_2nd  <= '0';
                nextState <= L_command_2;
              elsif en_l_spc = '1' then -- Output a space between each L output
                en_l_spc  <= '0';
                nextState <= L_SPC;

              elsif en_p_new = '1' then
                en_p_new <= '0';
                if P_num = 0 then -- If the output is the last digit of the P command, finishi the output
                  P_num     <= 3;
                  en_finish <= '1';
                  nextState <= finish_output;
                elsif P_num = 3 then -- If the output is the first digit of the P command, output carriage returns and line feeds
                  reg_command <= (others => '0');
                  nextState   <= PCR;
                else -- If the output is not the first or last byte of the P command, output P digits
                  nextState <= P_command;
                end if;
              elsif en_p_lf = '1' then -- Output a line feed
                en_p_lf   <= '0';
                nextState <= PLF;
              elsif en_p_pkvl_1 = '1' then -- Output the first digit of the peak value
                en_p_pkvl_1 <= '0';
                nextState   <= P_peakvalue_1;
              elsif en_p_pkvl_2 = '1' then -- Output the second digit of the peak value
                en_p_pkvl_2 <= '0';
                nextState   <= P_peakvalue_2;
              elsif en_p_spc = '1' then -- Output a space between each P output
                en_p_spc  <= '0';
                nextState <= P_SPC;
              elsif en_p_com = '1' then -- Output the peak coordinate
                en_p_com  <= '0';
                nextState <= P_command;

              else -- Reset and back to initial
                en_l_new    <= '0';
                en_l_1st    <= '0';
                en_l_2nd    <= '0';
                en_l_lf     <= '0';
                en_p_new    <= '0';
                en_p_lf     <= '0';
                en_p_pkvl_1 <= '0';
                en_p_pkvl_2 <= '0';
                en_p_com    <= '0';
                en_l_spc    <= '0';
                en_p_spc    <= '0';
                nextState   <= INIT;
              end if;
            else -- Repeating the current state if txDone is not 1
              nextState <= tx_feedback_PL;
            end if;

          when C_R =>
            if txDone = '1' then -- Make sure the Tx have finished the output
              txnow     <= '1';
              txData    <= CR;
              en_CR     <= '1';
              nextState <= waiting_fin;
            else
              nextState <= C_R; -- Repeating the current state
            end if;

          when L_F =>
            if txDone = '1' then -- Make sure the Tx have finished the output
              txnow     <= '1';
              txData    <= LF;
              en_LF     <= '1';
              nextState <= waiting_fin;
            else
              nextState <= L_F; -- Repeating the current state
            end if;

          when output_code_PL => -- Converting binary to ASCII output
            txnow         <= '1';
            if output_num <= "1001" then
              -- Send data with prefix "0011" if output_num ≤ 9
              txData <= ("0011" & output_num);
            elsif output_num > "1001" then
              -- Send data with prefix "0100" if output_num > 9
              txData <= ("0100" & (output_num - "1001"));
            else
              -- Default case: reset output_num and go to INIT state
              output_num <= "0000";
              nextState  <= INIT;
            end if;
            nextState <= tx_feedback_PL;

          when LCR => -- Output carriage return for L command
            txnow     <= '1';
            txData    <= CR;
            en_l_lf   <= '1';
            nextState <= waiting;

          when LLF => -- Output line feed for L command
            txnow     <= '1';
            txData    <= LF;
            en_l_1st  <= '1';
            nextState <= waiting;

          when L_command_1 => -- Output the first digit of the L command
            txnow      <= '1';
            output_num <= reg_dataResults(L_num)(7 downto 4); -- Get the first digit of the L command
            en_l_2nd   <= '1';
            nextState  <= output_code_PL;

          when L_command_2 => -- Output the second digit of the L command
            txnow      <= '1';
            output_num <= reg_dataResults(L_num)(3 downto 0); -- Get the second digit of the L command
            L_num      <= L_num + 1;
            en_l_spc   <= '1';
            nextState  <= output_code_PL;

          when L_SPC => -- Output a space between each L output
            txnow  <= '1';
            txData <= SPC;
            if L_num = 7 then -- If all the L command digits have been output, finish the output
              L_num     <= 0;
              nextState <= finish_output;
            else -- If there are more L command digits to output, continue outputting
              en_l_new  <= '1';
              nextState <= waiting;
            end if;

          when PCR => -- Output carriage return for P command
            txnow     <= '1';
            txData    <= CR;
            en_p_lf   <= '1';
            nextState <= waiting;

          when PLF => -- Output line feed for P command
            txnow       <= '1';
            txData      <= LF;
            en_p_pkvl_1 <= '1';
            nextState   <= waiting;

          when P_peakvalue_1 => -- Output the first digit of the peak value
            txnow       <= '1';
            output_num  <= reg_dataResults(3)(7 downto 4); -- Get the first digit of the peak value
            en_p_pkvl_2 <= '1';
            nextState   <= output_code_PL;

          when P_peakvalue_2 => -- Output the second digit of the peak value
            txnow      <= '1';
            output_num <= reg_dataResults(3)(3 downto 0); -- Get the second digit of the peak value
            en_p_spc   <= '1';
            nextState  <= output_code_PL;

          when P_SPC => -- Output a space between peakvalue and coordinate
            txnow     <= '1';
            txData    <= SPC;
            en_p_com  <= '1';
            nextState <= waiting;

          when P_command => -- Output the peak coordinate byte by byte
            txnow     <= '1';
            txData    <= "0011" & reg_maxIndex(P_num - 1); -- Output the peak coordinate with adding prefix "0011" to converse it to ASCII
            P_num     <= P_num - 1;
            en_p_new  <= '1';
            nextState <= waiting;

          when waiting => -- Wait for a clock cycle to ensure txDone down to 0
            nextState <= tx_feedback_PL;

          when tx_feedback_finish =>
            txnow <= '0'; -- Give signal to stop Tx output
            if txDone = '1' then -- Make sure the Tx have finished the output
              if en_finish = '1' then -- Output a carriage return after all outputs are finished
                en_finish <= '0';
                nextState <= C_R;
              elsif en_CR = '1' then -- Output a line feed after the carriage return
                en_CR     <= '0';
                nextState <= L_F;
              elsif en_LF = '1' then -- Back to initial
                en_LF     <= '0';
                nextState <= INIT;
              else -- Reset and back to initial
                en_finish <= '0';
                en_CR     <= '0';
                en_LF     <= '0';
                nextState <= INIT;
              end if;
            else -- Repeating the current state
              nextState <= tx_feedback_finish;
            end if;

          when waiting_fin => -- Wait for a clock cycle to ensure txDone down to 0
            nextState <= tx_feedback_finish;

          when finish_output => -- Finish the output
            en_finish <= '1';
            nextState <= tx_feedback_finish;
        end case;
      end if;
    end if;

  end process cmdProc_nextState;

  -- This part is used to control the output of Done signal
  reg_rxdone <= '1' when (curState = Done) else
    '0';
  rxdone <= reg_rxdone;

  -- This part is used to control the state transitions of the command processor
  Current_state : process (nextState)
  begin
    curState <= nextState;
  end process Current_state;

  -- Latches dataResults and maxIndex when seqDone is high; clears on reset
  Detect_seq : process (seqDone, clk, dataResults, maxIndex)
  begin
    if rising_edge (clk) then
      if seqDone = '1' then
        regnow          <= '1';
        reg_dataResults <= dataResults;
        reg_maxIndex    <= maxIndex;
      end if;
      if reset = '1' then
        regnow          <= '0';
        reg_dataResults <= (others => (others => '0'));
        reg_maxIndex    <= (others => "0000");
      end if;
    end if;
  end process Detect_seq;

  -- This part is used to control the error signal
  Detect_error : process (clk)
  begin
    if rising_edge(clk) then
      if reset = '1' then
        do_er <= '0';
        df_er <= '0';
      else
        do_er <= ovErr;
        df_er <= framErr;
      end if;
    end if;
  end process Detect_error;

end Behavioral;
