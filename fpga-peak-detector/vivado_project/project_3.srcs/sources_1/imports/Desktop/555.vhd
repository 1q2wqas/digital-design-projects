----------------------------------------------------------------------------------
-- Company: 
-- Engineer: 
-- 
-- Create Date: 2025/01/27 11:44:19
-- Design Name: 
-- Module Name: L - Behavioral
-- Project Name: 
-- Target Devices: 
-- Tool Versions: 
-- Description: 
-- 
-- Dependencies: 
-- 
-- Revision:
-- Revision 0.01 - File Created
-- Additional Comments:
-- 
----------------------------------------------------------------------------------

library IEEE;
use IEEE.STD_LOGIC_1164.all;
use work.common_pack.all;
library UNISIM;
use UNISIM.VCOMPONENTS.all;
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
  Error,
  L_CR_1,
  L_CR_2,
  L_LF_1,
  L_LF_2,
  L_command_1,
  L_command_2,
  P_CR_1,
  P_CR_2,
  P_LF_1,
  P_LF_2,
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
  new_line_1,
  new_line_2,
  output_count,
  finish_output,
  have_byte

  );

  signal curState, nextState             : state_type;
  signal reg_command                     : std_logic_vector(7 downto 0);
  signal num_digit_NNN                   : std_logic_vector(1 downto 0) := "00";
  signal reg_numWords_bcd                : BCD_ARRAY_TYPE(2 downto 0);
  signal Error_o, Error_f                : std_logic := '0';
  signal reg_NNN_0, reg_NNN_1, reg_NNN_2 : std_logic_vector(3 downto 0);
  signal ANNN_Available                  : std_logic := '0';
  signal en_Aa, en_A, en_P, en_L         : std_logic := '0';
  signal en_store                        : std_logic := '0';
  signal NNN_store_finish                : std_logic := '0';
  signal en_NNN_1, en_NNN_2              : std_logic;
  signal en_NNN_N, en_feedback, en_echo  : std_logic;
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
  signal en_p_finish, en_l_finish        : std_logic;
  signal en_finish                       : std_logic;
  signal counting_output                 : std_logic_vector(13 downto 0);
  signal regnow                          : std_logic;
  signal reg_maxIndex                    : BCD_ARRAY_TYPE(2 downto 0);
  signal maxIndex_output                 : std_logic_vector(7 downto 0);
  signal reg_dataResults                 : CHAR_ARRAY_TYPE(0 to RESULT_BYTE_NUM - 1);
  signal en_l_cr_2, en_l_lf_1, en_l_lf_2 : std_logic;
  signal en_p_cr_2, en_p_lf_1, en_p_lf_2 : std_logic;
  signal en_l_1st, en_l_2nd              : std_logic;
  signal en_p_com                        : std_logic;
  signal L_num                           : integer range 0 to 6 := 0;
  signal P_num                           : integer range 0 to 2 := 0;

  constant CR        : std_logic_vector(7 downto 0) := x"0D";
  constant LF        : std_logic_vector(7 downto 0) := x"0A";
  constant digit_NNN : std_logic_vector(1 downto 0) := "10";

begin
  cmdProc_nextState : process (clk)
  begin
    if rising_edge(clk) then
      if reset = '1' then
        nextState           <= INIT;
        reg_command         <= (others => '0');
        en_A                <= '0';
        en_L                <= '0';
        en_P                <= '0';
        en_Aa               <= '0';
        reg_NNN_0           <= (others => '0');
        reg_NNN_1           <= (others => '0');
        reg_NNN_2           <= (others => '0');
        num_digit_NNN       <= (others => '0');
        en_NNN_N            <= '0';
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
        Error_o             <= '0';
        Error_f             <= '0';
        txData              <= (others => '0');
        byte_store          <= (others => '0');
      else
        case curState is
          when INIT =>
            if rxnow = '1' then
              reg_command <= rxData;
              nextState   <= compare;
            else
              reg_command <= (others => '0');
            end if;

          when compare =>
            if reg_command = "01000001" or reg_command = "01100001" then
              nextState   <= Echo;
              en_Aa       <= '1';
              en_A        <= '1';
              en_feedback <= '1';
            elsif reg_command = "01010000" or reg_command = "01110000" then
              if ANNN_Available = '1' and regnow = '1' then --存疑
                en_P        <= '1';
                en_feedback <= '1';
                nextState   <= Echo;
              else
                en_P        <= '0';
                en_feedback <= '0';
                nextState   <= Error;
              end if;
            elsif reg_command = "01001100" or reg_command = "01101100" then
              if ANNN_Available = '1' and regnow = '1' then --存疑
                en_L        <= '1';
                en_feedback <= '1';
                nextState   <= Echo;
              else
                en_feedback <= '0';
                en_L        <= '0';
                nextState   <= Error;
              end if;
            else
              en_A        <= '0';
              en_Aa       <= '0';
              en_feedback <= '0';
              nextState   <= INIT;

            end if;

          when Done =>
            if en_A = '1' then
              nextState <= NNN_Received;
              en_A      <= '0';
            elsif en_NNN_N = '1' then
              nextState <= mid;
              en_NNN_N  <= '0';
            elsif en_store = '1' then
              nextState     <= NNN_Stored;
              en_store      <= '0';
              num_digit_NNN <= "00";
            else
              nextState     <= Done;
              en_store      <= '0';
              en_NNN_N      <= '0';
              num_digit_NNN <= "00";
              en_A          <= '0';
            end if;

          when Echo =>
            if en_feedback = '1' then
              txnow       <= '1';
              txData      <= rxData;
              en_feedback <= '0';
              en_echo     <= '1';
              nextState   <= tx_feedback;
            elsif en_feedback = '0' then
              if en_Aa = '1' then
                nextState <= Done;
                en_Aa     <= '0';
              elsif en_P = '1' then
                en_p_new  <= '1';
                en_P      <= '0';
                nextState <= tx_feedback_PL;
              elsif en_L = '1' then
                en_l_new  <= '1';
                en_L      <= '0';
                nextState <= tx_feedback_PL;
              elsif en_A = '1' or en_NNN_N = '1' or en_store = '1' then
                nextState <= Done;
              end if;
            else
              txnow       <= '0';
              txData      <= rxData;
              en_feedback <= '0';
              en_echo     <= '0';
              nextState   <= Echo;
            end if;

          when mid =>

            if rxnow = '0' then
              nextState <= NNN_Received;
            else
              nextState <= mid;
            end if;

          when NNN_Received =>
            if rxnow = '1' then
              if rxData >= "00110000" and rxData <= "00111001" then
                if num_digit_NNN = "00" then
                  reg_NNN_0     <= rxData(3 downto 0);
                  en_NNN_N      <= '1';
                  num_digit_NNN <= num_digit_NNN + 1;
                  nextState     <= Echo;
                  en_feedback   <= '1';
                  en_NNN_1      <= '0';
                elsif num_digit_NNN = "01" then
                  if en_NNN_1 = '0' then
                    en_NNN_1 <= '1';
                  else
                    reg_NNN_1     <= rxData(3 downto 0);
                    en_NNN_N      <= '1';
                    num_digit_NNN <= num_digit_NNN + 1;
                    nextState     <= Echo;
                    en_feedback   <= '1';
                    en_NNN_1      <= '0';
                    en_NNN_2      <= '0';
                  end if;
                elsif num_digit_NNN = "10" then
                  if en_NNN_2 = '0' then
                    en_NNN_2 <= '1';
                  else
                    reg_NNN_2      <= rxData(3 downto 0);
                    en_store       <= '1';
                    en_NNN_2       <= '0';
                    en_feedback    <= '1';
                    nextState      <= Echo;
                    ANNN_Available <= '0';
                    en_line_1        <= '0';
                    en_line_2        <= '0';
                  end if;
                else
                  reg_NNN_0      <= (others => '0');
                  reg_NNN_1      <= (others => '0');
                  reg_NNN_2      <= (others => '0');
                  en_NNN_N       <= '0';
                  en_NNN_1       <= '0';
                  en_NNN_2       <= '0';
                  num_digit_NNN  <= "00";
                  nextState      <= NNN_Received;
                  en_store       <= '0';
                  ANNN_Available <= '0';
                  en_feedback    <= '0';
                end if;
              else
                nextState <= compare;
              end if;
            else
              nextState <= NNN_Received;
            end if;

          when NNN_Stored =>

            reg_numWords_bcd(0) <= reg_NNN_2;
            reg_numWords_bcd(1) <= reg_NNN_1;
            reg_numWords_bcd(2) <= reg_NNN_0;
            nextState           <= NNN_tran;

          when NNN_tran =>

            numWords_bcd(0)  <= reg_numWords_bcd(0);
            numWords_bcd(1)  <= reg_numWords_bcd(1);
            numWords_bcd(2)  <= reg_numWords_bcd(2);
            NNN_store_finish <= '1';
            ANNN_Available   <= '1';
            reg_command      <= (others => '0');
            counting_output  <= ("000" & reg_NNN_0) * "1100100" + ("000" & reg_NNN_1) * "0001010" + reg_NNN_2;
            nextState        <= new_line_1;
            en_tran          <= '1';
            en_line_1          <= '0';

          when waiting_byte =>
            start <= '0';
            if dataReady = '1' then
              start        <= '0';
              nextState    <= have_byte;
              counting_num <= '0';
            elsif reg_start = '1' then
              start <= '0';
            elsif reg_start = '0' then
              nextState <= waiting_byte;
            else
              reg_start <= '0';
              nextState <= Error;
            end if;

          when have_byte =>
            start     <= '0';
            reg_start <= '1';
            nextState <= output_data_1;

          when output_count =>
            if counting_output = "00000000000000" then
              nextState <= finish_output;
            else
              counting_output <= counting_output - 1;
              reg_start       <= '0';
              start           <= '1';
              nextState       <= waiting_byte;
            end if;

          when output_data_1 =>
            output_num <= byte(7 downto 4);
            nextState  <= output_code;

          when output_data_2 =>
            counting_num <= '1';
            output_num   <= byte(3 downto 0);
            nextState    <= output_code;
          when output_data_3 =>
            en_output_space <= '1';
            txData          <= "00100000";
            txnow           <= '1';
            nextState       <= tx_feedback;
            counting_num    <= '0';

          when output_code =>
            txnow          <= '1';
            en_output_code <= '1';
            if output_num <= "1001" then
              txData         <= ("0011" & output_num);
            elsif output_num > "1001" then
              txData         <= ("0100" & (output_num -"1001"));
            else
              output_num <= "0000";
              nextState <= Error;
            end if;
            nextState <= tx_feedback;

          when tx_feedback =>
            txnow <= '0';
            if en_echo = '1' then
              nextState <= Echo;
              en_echo   <= '0';
            elsif en_output_space = '1' then
              en_output_space <= '0';
              counting_num <= '0';
              nextState    <= output_count;
            elsif en_line_1 = '1' then
              en_line_1 <= '0';
              nextState <= new_line_2;
            elsif en_p_finish = '1' then
              en_p_finish <= '0';
              nextState   <= finish_output;
            elsif en_l_finish = '1' then
              en_l_finish <= '0';
              nextState   <= finish_output;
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
                en_tran <= '0';
                en_finish <= '0';
                nextState <= Error;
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
                nextState <= Error;
              end if;
            else
              en_echo <= '0';
              en_output_space <= '0';
              en_line_1 <= '0';
              en_line_2 <= '0';
              en_p_finish <= '0';
              en_l_finish <= '0';
              en_output_code <= '0';
              nextState <= Error;
            end if;

          when new_line_1 =>
            txnow <= '1';
            txData    <= "00001010";
            en_line_1   <= '1';
            nextState <= tx_feedback;
          
          when new_line_2 =>
            txnow <= '1';
            txData    <= "00001101";
            nextState <= tx_feedback;
            en_line_2   <= '1';   

          when tx_feedback_PL =>
            txnow <= '0';
            if en_l_new = '1' then
              en_l_new <= '0';
              if L_num = 7 then 
                L_num <= 0;
                en_finish <= '1';
                nextState <= finish_output;
              else
                nextState <= L_CR_1;
              end if;
            elsif en_l_lf_1 = '1' then
              en_l_lf_1 <= '0';
              nextState <= L_LF_1;
            elsif en_l_1st = '1' then
              en_l_1st <= '0';
              nextState <= L_command_1;
            elsif en_l_2nd = '1' then
              en_l_2nd <= '0';
              nextState <= L_command_2;
            elsif en_l_cr_2 = '1' then
              en_l_cr_2 <= '0';
              nextState <= L_CR_2;
            elsif en_l_lf_2 = '1' then
              en_l_lf_2 <= '0';
              nextState <= L_LF_2;
            
            elsif en_p_new = '1' then
              en_p_new <= '0';
              if P_num = 3 then 
                P_num <= 0;
                en_finish <= '1';
                nextState <= finish_output;
              else
                nextState <= P_CR_1;
              end if;
            elsif en_p_lf_1 = '1' then
              en_p_lf_1 <= '0';
              nextState <= P_LF_1;
            elsif en_p_com = '1' then
              en_p_com <= '0';
              nextState <= P_command;
            elsif en_p_cr_2 = '1' then
              en_p_cr_2 <= '0';
              nextState <= P_CR_2;
            elsif en_p_lf_2 = '1' then
              en_p_lf_2 <= '0';
              nextState <= P_LF_2;
            
            else
              en_l_new <= '0';
              en_l_lf_1 <= '0';
              en_l_1st <= '0';
              en_l_2nd <= '0';
              en_l_cr_2 <= '0';
              en_l_lf_2 <= '0';
              nextState <= Error;
            end if;
          
          when output_code_PL =>
            txnow          <= '1';
            en_output_code <= '1';
            if output_num <= "1001" then
              txData         <= ("0011" & output_num);
            elsif output_num > "1001" then
              txData         <= ("0100" & (output_num -"1001"));
            else
              output_num <= "0000";
              nextState <= Error;
            end if;
            nextState <= tx_feedback_PL;

          when L_CR_1 =>
            txnow <= '1';
            txData <= CR;
            en_l_lf_1 <= '1';
            nextState <= tx_feedback_PL;

          when L_LF_1 =>
            txnow <= '1';
            txData <= LF;
            en_l_1st <= '1';
            nextState <= tx_feedback_PL;
          
          when L_command_1 =>
            txnow <= '1';
            output_num <= reg_dataResults(L_num)(7 downto 4);
            en_l_2nd <= '1';
            nextState <= output_code_PL;
          
          when L_command_2 =>
            txnow <= '1';
            output_num <= reg_dataResults(L_num)(3 downto 0);
            en_l_cr_2 <= '1';
            nextState <= output_code_PL;

          when L_CR_2 =>
            txnow <= '1';
            txData <= CR;
            en_l_lf_2 <= '1';
            nextState <= tx_feedback_PL;

          when L_LF_2 =>
            txnow <= '1';
            txData <= LF;
            L_num <= L_num + 1;
            en_l_new <= '1';
            nextState <= tx_feedback_PL;
          
          when P_CR_1 =>
            txnow <= '1';
            txData <= CR;
            en_p_lf_1 <= '1';
            nextState <= tx_feedback_PL;

          when P_LF_1 =>
            txnow <= '1';
            txData <= LF;
            en_p_com <= '1';
            nextState <= tx_feedback_PL;
          
          when P_command =>
            txnow <= '1';
            output_num <= "0000" & reg_maxIndex(P_num);
            en_p_cr_2 <= '1';
            nextState <= output_code_PL;

          when P_CR_2 =>
            txnow <= '1';
            txData <= CR;
            en_p_lf_2 <= '1';
            nextState <= tx_feedback_PL;

          when P_LF_2 =>
            txnow <= '1';
            txData <= LF;
            P_num <= P_num + 1;
            en_p_new <= '1';
            nextState <= tx_feedback_PL;

          -- when L_command =>
          --   txnow <= '1';
          --   L_substate <= 1;
          --   while L_substate /= 0 loop
          --     case L_substate is
          --       when 0 =>
          --         L_substate <= 1;
          --       when 1 =>
          --         txData     <= CR;
          --         L_substate <= 2;
          --       when 2 =>
          --         txData     <= LF;
          --         L_substate <= 3;
          --       when 3 =>
          --         output_num <= dataResults(L_counter)(7 downto 4);
          --         L_substate <= 4;
          --         en_l_continue <= '1';
          --         nextState  <= output_code;
          --       when 4 =>
          --         output_num <= dataResults(L_counter)(3 downto 0);
          --         L_substate <= 5;
          --         en_l_continue <= '1';
          --         nextState  <= output_code;
          --       when 5 =>
          --         txData     <= CR;
          --         L_substate <= 6;
          --       when 6 =>
          --         txData     <= LF;
          --         L_substate <= 7;
          --       when 7 =>
          --         L_substate <= 0;
          --         L_counter    <= L_counter + 1;
          --         if L_counter <= 6 then
          --           en_l_new     <= '1';
          --           nextState    <= tx_feedback;
          --         else
          --           en_l_finish <= '1';
          --           L_counter   <= 0;
          --           nextState   <= tx_feedback;
          --         end if;
          --     end case;
          --   end loop;
  
          -- when P_command =>
          --   txnow <= '1';
          --   P_substate <= 1;
          --   while P_substate /= 0 loop
          --     case P_substate is
          --       when 0 =>
          --         P_substate <= 1;
          --       when 1 =>
          --         txData     <= CR;
          --         P_substate <= 2;
          --       when 2 =>
          --         txData     <= LF;
          --         P_substate <= 3;
          --       when 3 =>
          --         reg_maxIndex <= "0000" & maxIndex(P_counter);
          --         txData       <= reg_maxIndex;
          --         P_substate   <= 4;
          --       when 4 =>
          --         txData     <= CR;
          --         P_substate <= 5;
          --       when 5 =>
          --         txData     <= LF;
          --         P_substate <= 6;
          --       when 6 =>
          --         P_counter    <= P_counter + 1;
          --         if P_counter <= 2 then
          --           en_p_new     <= '1';
          --           nextState    <= tx_feedback;
          --         else
          --           en_p_finish <= '1';
          --           P_counter   <= 0;
          --           nextState   <= tx_feedback;
          --         end if;
          --         P_substate <= 0;
          --     end case;
          --   end loop;

          when finish_output =>
            en_finish <= '1';
            nextState <= new_line_1;

          when Error =>
            if ovErr = '1' then
              Error_o <= '1';
            elsif framErr = '1' then
              Error_f <= '1';
            else
              Error_o <= '0';
              Error_f <= '0';
            end if;
        end case;
      end if;
    end if;

  end process cmdProc_nextState;
  reg_rxdone <= '1' when (curState = Done) else
    '0';
  rxdone <= reg_rxdone;

  Current_state : process (clk)
  begin
    if rising_edge(clk) then
      if reset = '1' then
        curState <= INIT;
      else
        curState <= nextState;
      end if;
    end if;
  end process Current_state;

  Detect_seq : process (seqDone)
  begin
    if falling_edge(seqDone) then
      regnow <= '1';
      reg_dataResults <= dataResults;
      reg_maxIndex <= maxIndex;
    end if;
  end process Detect_seq;

end Behavioral;

