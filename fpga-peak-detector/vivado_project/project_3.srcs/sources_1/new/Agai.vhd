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

--start怎么处理，是如何要求？
--为什么为命令处理器模拟运行添加common_pack会报错？

library IEEE;
use IEEE.STD_LOGIC_1164.ALL;
use work.common_pack.all;
library UNISIM;
use UNISIM.VCOMPONENTS.ALL;
use ieee.std_logic_unsigned.all;


entity cmdProc is
  Port (
  clk:          in std_logic;
  reset:        in std_logic;
  rxData:       in std_logic_vector(7 downto 0);
  rxnow:        in std_logic;
  rxdone:       out std_logic := '0';
  ovErr:        in std_logic;
  framErr:      in std_logic;
  txData:       out std_logic_vector(7 downto 0);
  txnow:        out std_logic := '0';
  txdone:       in std_logic;
  start:        out std_logic:= '0';
  numWords_bcd: out BCD_ARRAY_TYPE(2 downto 0);
  dataReady:    in std_logic;
  byte:         in STD_LOGIC_VECTOR(7 downto 0);
  maxIndex:     in BCD_ARRAY_TYPE(2 downto 0);
  dataResults:  in  CHAR_ARRAY_TYPE(0 to RESULT_BYTE_NUM-1);
  seqDone:      in std_logic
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
      P_command,
      L_command,
      NNN_tran,
      Echo,
      Compare,
      NNN_Stored
    );
  
  signal curState, nextState: state_type;
  signal reg_command: std_logic_vector(7 downto 0);
  signal num_digit_NNN: std_logic_vector(1 downto 0):= "00";
  signal reg_numWords_bcd: BCD_ARRAY_TYPE(2 downto 0);
  signal Error_o, Error_f: std_logic:= '0';
  signal reg_NNN_0, reg_NNN_1, reg_NNN_2: std_logic_vector(3 downto 0);
  signal ANNN_Available: std_logic:= '0';
  signal en_Aa, en_A, en_P, en_L : std_logic := '0';
  signal en_store: std_logic:= '0';
  signal NNN_store_finish: std_logic:= '0';
  signal en_NNN_0, en_NNN_1, en_NNN_2: std_logic;
  signal en_NNN_N: std_logic;
  signal reg_rxdone: std_logic;
  signal en_false: std_logic;



  constant digit_NNN: std_logic_vector(1 downto 0) := "10";

  begin
    cmdProc_nextState: process (clk)
    begin
      if rising_edge(clk) then
        if reset = '1' then
          nextState <= INIT;
          reg_command <= (others => '0');
          en_A <= '0';
          en_L <= '0';
          en_P <= '0';
          en_Aa <= '0';
          reg_NNN_0 <= (others => '0');
          reg_NNN_1 <= (others => '0');
          reg_NNN_2 <= (others => '0');
          num_digit_NNN <= (others => '0');
          en_NNN_N <= '0';
          en_NNN_0 <= '0';
          en_NNN_1 <= '0';
          en_NNN_2 <= '0';
          en_store <= '0';
          num_digit_NNN <= "00";
          reg_numWords_bcd(0) <= (others => '0');
          reg_numWords_bcd(1) <= (others => '0');
          reg_numWords_bcd(2) <= (others => '0');
          numWords_bcd(0)     <= (others => '0');
          numWords_bcd(1)     <= (others => '0');
          numWords_bcd(2)     <= (others => '0');
          ANNN_Available <= '0';
          Error_o <= '0';
          Error_f <= '0';
          txData <= (others => '0');
        else
          case curState is
            when INIT =>
                if rxnow = '1' then
                    reg_command <= rxData;
                  nextState <= Compare;
                else
                  reg_command <= (others => '0');
                  nextState <= INIT;
                end if;  
            
            when Compare =>
              
              if reg_command = "01000001" or reg_command = "01100001" then
                nextState <= Echo;
                en_Aa <= '1';
                en_A <= '1';
              elsif reg_command = "01010000" or reg_command = "01110000" then
                if ANNN_Available = '1' and seqDone = '1' then --存疑
                  en_P <= '1';
                  nextState <= Echo;
                else
                  en_P <= '0';
                  nextState <= Error;
                end if;
              elsif reg_command = "01001100" or reg_command = "01101100" then
                if ANNN_Available = '1' and seqDone = '1' then --存疑
                  en_L <= '1';
                  nextState <= Echo;
                else
                  en_L <= '0';
                  nextState <= Error;
                end if;
              else
                en_A <= '0';
                en_Aa <= '0';
                nextState <= Compare;
                
              end if;
    


            -- when A_received =>
            --     nextState <= Done;


            when Done =>
                  if en_A = '1' then
                    nextState <= NNN_Received;
                    en_A <= '0';
                  elsif en_NNN_N = '1' then
                    nextState <= mid;
                    en_NNN_N <= '0';
                  elsif en_store = '1' then
                    nextState <= NNN_Stored;
                    en_store <= '0';
                    num_digit_NNN <= "00";
                  else
                    if en_NNN_0 = '0' then
                      en_NNN_0 <= '1';
                    else
                      en_NNN_0 <= '0';
                      nextState <= Done;
                      en_store <= '0';
                      en_NNN_N <= '0';
                    end if;
                  end if;

              
            when Echo =>
                txData <= rxData;
                if en_Aa = '1' then
                    nextState <= Done;
                elsif en_P = '1' then
                    nextState <= P_command;
                    en_P <= '0';
                elsif en_L = '1' then
                    nextState <= L_command;
                    en_L <= '0';
                elsif en_A = '1' or en_NNN_N = '1' or en_store = '1'then
                    nextState <= Done;
                elsif en_false = '1' then
                    nextState <= Compare;
                    en_false <= '0';
                else
                    nextState <= INIT;
                    en_P <= '0';
                    en_L <= '0';
                    en_false <= '0';
                end if;
                
                
                
            when mid =>

                  if rxnow = '0' then
                    nextState <= NNN_Received;
                  else
                    nextState <= mid;
               end if;

              
              
            when NNN_Received =>
                  if rxnow = '1' then
                    reg_command <= rxData;
                    if rxData >= "00110000" and rxData <= "00111001" then
                        if num_digit_NNN = "00" then
                          reg_NNN_0 <= rxData(3 downto 0);
                          en_NNN_N <= '1';
                          num_digit_NNN <= num_digit_NNN + 1;
                          nextState <= Echo;
                          en_NNN_1 <= '0';
                        elsif num_digit_NNN = "01" then
                          if en_NNN_1 = '0' then
                            en_NNN_1 <= '1';
                          else
                              reg_NNN_1 <= rxData(3 downto 0);
                              en_NNN_N <= '1';
                              num_digit_NNN <= num_digit_NNN + 1;
                              nextState <= Echo;
                              en_NNN_1 <= '0';
                              en_NNN_2 <= '0';
                          end if;
                        elsif num_digit_NNN = "10" then
                          if en_NNN_2 = '0' then
                            en_NNN_2 <= '1';
                          else
                            reg_NNN_2 <= rxData(3 downto 0);
                            en_store <= '1';
                            en_NNN_2 <= '0';
                            nextState <= Echo;
                            ANNN_Available <= '0';
                          end if;
                        else
                          reg_NNN_0 <= (others => '0');
                          reg_NNN_1 <= (others => '0');
                          reg_NNN_2 <= (others => '0');
                          en_NNN_N <= '0';
                          en_NNN_1 <= '0';
                          en_NNN_2 <= '0';
                          num_digit_NNN <= "00";
                          nextState <= NNN_Received;
                          en_store <= '0';
                          ANNN_Available <= '0';
                          
                        end if;
                    else
                        nextState <= echo;
                        
                        en_false <= '1';
                       
                    end if;
                  else
                    nextState <= NNN_Received;
                  end if;

              

            when NNN_Stored =>

                reg_numWords_bcd(0) <= reg_NNN_2;
                reg_numWords_bcd(1) <= reg_NNN_1;
                reg_numWords_bcd(2) <= reg_NNN_0;
                nextState <= NNN_tran;

              
              
            when NNN_tran =>

                numWords_bcd(0) <= reg_numWords_bcd(0);
                numWords_bcd(1) <= reg_numWords_bcd(1);
                numWords_bcd(2) <= reg_numWords_bcd(2);
                NNN_store_finish <= '1';
                ANNN_Available <= '1';
                reg_command <= (others => '0');             
                nextState <= INIT;

              
              
            when L_command =>

            when P_command =>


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



    Current_state: process (clk)
    begin
      if rising_edge(clk) then
        if reset = '1' then
          curState <= INIT;
        else
          curState <= nextState;
        end if;
      end if;
    end process Current_state;

end Behavioral;
